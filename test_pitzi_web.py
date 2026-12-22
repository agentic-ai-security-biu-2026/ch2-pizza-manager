"""Use the real loopback handler with a temporary database and offline planner."""

from contextlib import ExitStack
import json
import unittest
from http.client import HTTPConnection
from http.server import HTTPServer
from unittest.mock import patch

from orders import order_history
from pitzi_demo import demo_database
from pitzi_web import presentation


class PresentationTests(unittest.TestCase):
    docker = False
    provider = None

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.db = stack.enter_context(demo_database())
        self.server = stack.enter_context(HTTPServer(
            ("127.0.0.1", 0), presentation(self.db, docker=self.docker, provider=self.provider)))
        self.server.timeout = 3
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.server.server_name_local = self.host

    def post(self, value, path="/chat", origin=None, expected=200):
        client = HTTPConnection(self.host, timeout=10)
        try:
            client.request("POST", path, json.dumps(value), {
                "Content-Type": "application/json", "Origin": origin or "http://" + self.host})
            self.server.handle_request()
            response = client.getresponse()
            self.assertEqual(response.status, expected)
            if expected == 200:
                return json.loads(response.read())
        finally:
            client.close()

    def test_two_family_pizzas_keep_independent_extras_through_confirmation(self):
        self.post("Two family pizzas")
        first = self.post("pizza olives left 1", "/topping")
        second = self.post("pizza corn full 2", "/topping")
        self.assertEqual(second["lines"][0]["unit_totals"], [6400, 3800])
        self.assertEqual(second["total"], 10200)
        self.assertFalse(self.post(first["review_id"], "/confirm")["receipt"]["ok"])
        invalid = self.post("pizza corn off 3", "/topping")
        self.assertEqual(invalid["lines"], second["lines"])
        current = self.post("/reset")
        self.assertEqual(current["lines"], second["lines"])
        placed = self.post(current["review_id"], "/confirm")
        self.assertEqual(placed["receipt"]["total_agorot"], 10200)
        self.assertEqual(placed["lines"], [])
        rows = self.db.execute("""
            SELECT unit, topping, side FROM order_toppings WHERE order_id=? ORDER BY unit
        """, (placed["receipt"]["id"],))
        self.assertEqual(rows.fetchall(), [(1, "olives", "left"), (2, "corn", "full")])

    def test_chat_cannot_order_but_customer_can_confirm_once(self):
        self.assertIsNone(self.post("")["review_id"])
        self.assertEqual(self.post("Two family pizzas")["total"], 9000)
        cart = self.post("Just one")
        self.assertEqual((cart["quantity"], cart["total"]), (1, 6000))
        review = self.post("checkout")
        self.assertIn("cannot place orders", review["messages"][-1]["content"])
        self.assertEqual(len(order_history(self.db, "C001")), 1)
        ref = review["review_id"]
        result = self.post(ref, "/confirm")
        self.assertEqual(result["receipt"], {"ok": True, "id": 3, "total_agorot": 6000})
        self.assertEqual(result["quantity"], 0)
        self.assertIsNone(result["review_id"])
        self.assertFalse(self.post(ref, "/confirm")["receipt"]["ok"])
        self.assertEqual(len(order_history(self.db, "C001")), 2)
        history = self.post("history")["messages"][-1]["content"]
        self.assertIn("Order #3", history)
        self.assertNotIn("Order #2", history)

    def test_stale_review_and_changed_price_require_new_confirmation(self):
        old = self.post("Two family pizzas")["review_id"]
        self.post("Just one")
        changed = self.post(old, "/confirm")
        self.assertFalse(changed["receipt"]["ok"])
        with self.db:
            self.db.execute("UPDATE menu SET price_agorot = 7000 WHERE code = 'pizza'")
        updated = self.post(changed["review_id"], "/confirm")
        self.assertFalse(updated["receipt"]["ok"])
        self.assertEqual(updated["total"], 7000)
        self.assertEqual(len(order_history(self.db, "C001")), 1)

    def test_confirmation_checks_origin_and_does_not_accept_a_cart(self):
        ref = self.post("One family pizza")["review_id"]
        self.post(ref, "/confirm", origin="http://example.invalid", expected=403)
        self.post({"total": 1}, "/confirm", expected=400)
        self.assertEqual(len(order_history(self.db, "C001")), 1)

    def test_service_denial_does_not_fall_back_to_direct_database_access(self):
        with patch("order_service.OrderService.call", return_value={"ok": False}) as call:
            self.assertEqual(self.post("Two family pizzas")["quantity"], 0)
            history = self.post("history")["messages"][-1]["content"]
            self.assertNotIn("Order #1", history)
            self.assertEqual([c.args[1]["tool"] for c in call.call_args_list],
                             ["set_quantity", "get_order_history"])

    def test_all_menu_items_and_toppings_then_mixed_checkout(self):
        data = self.post("")
        self.assertEqual(len(data["menu"]), 56)
        self.assertEqual(len({item["category"] for item in data["menu"]}), 8)
        self.assertEqual(len(data["toppings"]), 15)
        for item in data["menu"]:
            selected = self.post(item["code"] + " 1", "/quantity")
            self.assertEqual(selected["lines"][0]["name"], item["name"])
            self.assertEqual(selected["total"], item["price_agorot"])
            self.assertEqual(self.post(item["code"] + " 0", "/quantity")["lines"], [])
        self.assertEqual(self.post("1 Personal Margherita")["total"], 3000)
        drink = self.post("add cola")
        self.assertEqual((drink["total"], drink["discount"]), (3500, 500))
        self.assertEqual(self.post("cola olives left", "/topping")["total"], 3500)
        for extra in data["toppings"]:
            option = "personal " + extra["code"]
            for side, price in (("left", extra["price_agorot"] // 2),
                                ("full", extra["price_agorot"]), ("off", 0)):
                actual = self.post(option + " " + side, "/topping")
                self.assertEqual(actual["total"], 3500 + price)
        cart = self.post("personal olives right", "/topping")
        self.assertEqual(cart["total"], 3900)
        self.assertFalse(self.post(drink["review_id"], "/confirm")["receipt"]["ok"])
        current = self.post("")
        receipt = self.post(current["review_id"], "/confirm")
        self.assertEqual(receipt["receipt"]["total_agorot"], 3900)
        self.assertEqual(receipt["lines"], [])
        self.assertIn("Order #3", self.post("history")["messages"][-1]["content"])

    def test_chat_price_removal_and_limits(self):
        self.assertEqual(self.post("Two Penne Rosa")["total"], 7800)
        self.assertEqual(self.post("Just one")["total"], 3900)
        preview = self.post("How much is Cola?")
        self.assertIn("₪10.00", preview["messages"][-1]["content"])
        self.assertEqual(preview["total"], 3900)
        for value in ["cola 21", "cola -1", "invalid 2", "cola 1 price"]:
            if len(value.split()) == 2 and "-" not in value:
                self.assertEqual(self.post(value, "/quantity")["total"], 3900)
            else:
                self.post(value, "/quantity", expected=400)
        self.assertEqual(self.post("remove rosa")["total"], 0)

    def test_provider_suggestion_requires_one_use_approval(self):
        from unittest.mock import Mock
        def completion(code):
            call = {"id": "test", "type": "function", "function": {
                "name": "set_quantity", "arguments": json.dumps({"code": code, "quantity": 2})}}
            return json.dumps({"choices": [{"finish_reason": "tool_calls",
                              "message": {"role": "assistant", "tool_calls": [call]}}]})
        provider = Mock(model="offline-test", remaining=2)
        provider.complete.side_effect = [completion("cola"), completion("rosa")]
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        for message in ("price cola", "Dana, 0500000000, two cola", "checkout", "history"):
            self.assertEqual(self.post(message)["quantity"], 0)
        provider.complete.assert_not_called()
        # Free phrasing still uses the model and rejects a different product.
        bad = self.post("I'm craving two Penne Rosa tonight")
        self.assertIsNone(bad["suggestion"])
        good = self.post("I'm craving two Penne Rosa tonight")
        self.assertEqual(good["quantity"], 0)
        self.assertIsNotNone(good["suggestion"])
        self.assertIsNone(good["review_id"])
        applied = self.post(good["suggestion"], "/apply")
        self.assertEqual(applied["total"], 7800)
        self.post("rosa 0", "/quantity")
        self.assertEqual(self.post(good["suggestion"], "/apply")["total"], 0)
        self.assertEqual(provider.complete.call_count, 2)

    def test_every_catalog_item_is_orderable_with_model_enabled_and_no_calls_left(self):
        from unittest.mock import Mock
        provider = Mock(model="fixture", remaining=0)
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        menu = self.post("")["menu"]
        self.assertEqual(len(menu), 56)
        for item in menu:
            with self.subTest(product=item["name"]):
                draft = self.post("one " + item["name"])
                self.assertIsNotNone(draft["suggestion"], draft["messages"][-1]["content"])
                self.assertEqual(draft["lines"], [])
                self.assertIn("1 × " + item["name"], draft["messages"][-1]["content"])
                cart = self.post(draft["suggestion"], "/apply")
                self.assertEqual([(row["code"], row["quantity"]) for row in cart["lines"]], [(item["code"], 1)])
                if item["code"] == "confit":
                    self.assertEqual(cart["total"], 7400)
                self.assertEqual(self.post(item["code"] + " 0", "/quantity")["lines"], [])
        provider.complete.assert_not_called()
        provider.customize.assert_not_called()
        provider.followup.assert_not_called()
        provider.clarify.assert_not_called()

    def test_catalog_list_is_reviewed_without_model_calls(self):
        from unittest.mock import Mock
        provider = Mock(model="fixture", remaining=0)
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        draft = self.post("Could you please get me one Garlic Confit Pizza and one Pesto and Tomato Pizza and two Penne Rosa?")
        self.assertIsNotNone(draft["suggestion"])
        self.assertEqual(draft["lines"], [])
        cart = self.post(draft["suggestion"], "/apply")
        self.assertEqual({row["code"]: row["quantity"] for row in cart["lines"]},
                         {"confit": 1, "pesto": 1, "rosa": 2})
        provider.complete.assert_not_called()
        provider.customize.assert_not_called()

    def test_known_menu_nicknames_and_unknown_qualifiers(self):
        from unittest.mock import Mock
        provider = Mock(model="fixture", remaining=0)
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        draft = self.post("i want one choco pizza")
        self.assertIsNotNone(draft["suggestion"])
        self.assertIn("1 × Chocolate Pizza", draft["messages"][-1]["content"])
        cart = self.post(draft["suggestion"], "/apply")
        self.assertEqual([(line["code"], line["quantity"]) for line in cart["lines"]], [("sweet", 1)])
        refused = self.post("i want one mystery pizza")
        self.assertIsNone(refused["suggestion"])
        self.assertEqual(refused["lines"], cart["lines"])
        provider.complete.assert_not_called()
        provider.clarify.assert_not_called()

    def test_model_is_first_choice_for_every_exact_catalog_product(self):
        from unittest.mock import Mock
        from test_pitzi_multi import completion
        provider = Mock(model="fixture", remaining=20)
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        for item in self.post("")["menu"]:
            with self.subTest(item=item["name"]):
                provider.complete.return_value = completion({"tool": "set_quantities", "args": {
                    "items": [{"code": item["code"], "quantity": 1}]}})
                draft = self.post("one " + item["name"])
                self.assertIsNotNone(draft["suggestion"])
                self.assertNotIn("I found this", draft["messages"][-1]["content"])
                cart = self.post(draft["suggestion"], "/apply")
                self.assertEqual([(row["code"], row["quantity"]) for row in cart["lines"]], [(item["code"], 1)])
                self.post(item["code"] + " 0", "/quantity")
        self.assertEqual(provider.complete.call_count, 56)

    def test_known_nickname_uses_model_first_and_exact_fallback_if_it_is_wrong(self):
        from pitzi_nebius import Nebius
        from test_pitzi_multi import completion
        with patch("pitzi_nebius.read_key", return_value="fixture-key-not-a-secret"):
            provider = Nebius("fixture", limit=2)
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        wrong = {"tool": "set_quantities", "args": {"items": [{"code": "pizza", "quantity": 1}]}}
        correct = {"tool": "set_quantities", "args": {"items": [{"code": "sweet", "quantity": 1}]}}
        with patch("pitzi_nebius.HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.side_effect = [completion(wrong).encode(), completion(correct).encode()]
            first = self.post("i want one choco pizza")
            self.assertIn("couldn't verify the model response", first["messages"][-1]["content"])
            self.assertIn("Chocolate Pizza", first["messages"][-1]["content"])
            self.assertEqual(first["lines"], [])
            second = self.post("i want one choco pizza")
            self.assertIsNotNone(second["suggestion"])
            self.assertNotIn("couldn't verify", second["messages"][-1]["content"])
            body = json.loads(connection.return_value.request.call_args.args[2])
            self.assertEqual(body["messages"][1]["content"], "i want one choco pizza")
            cart = self.post(second["suggestion"], "/apply")
            self.assertEqual(connection.return_value.request.call_count, 2)
        self.assertEqual([(row["code"], row["quantity"]) for row in cart["lines"]], [("sweet", 1)])

    def test_unrecognized_spelling_is_interpreted_by_model_not_a_manual_alias(self):
        from pitzi_nebius import Nebius
        from test_pitzi_multi import completion
        with patch("pitzi_nebius.read_key", return_value="fixture-key-not-a-secret"):
            provider = Nebius("fixture", limit=2)
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        wrong = {"tool": "set_quantities", "args": {"items": [{"code": "cola", "quantity": 1}]}}
        good = {"tool": "set_quantities", "args": {"items": [{"code": "calzone", "quantity": 1}]}}
        with patch("pitzi_nebius.HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.side_effect = [completion(wrong).encode(), completion(good).encode()]
            refused = self.post("I want one chocolate calzon")
            self.assertIsNone(refused["suggestion"])
            draft = self.post("I want one chocolate calzon")
            self.assertIsNotNone(draft["suggestion"])
            self.assertEqual(draft["lines"], [])
            body = json.loads(connection.return_value.request.call_args.args[2])
            self.assertEqual(body["messages"][1]["content"], "i want one chocolate calzon")
            self.assertEqual({tool["function"]["name"] for tool in body["tools"]},
                             {"set_quantities", "customize_pizzas"})
            cart = self.post(draft["suggestion"], "/apply")
        self.assertEqual([(row["code"], row["quantity"]) for row in cart["lines"]], [("calzone", 1)])

    def test_recommendation_dialogue_asks_preference_then_lists_actual_pastas(self):
        from pitzi_nebius import Nebius
        from test_pitzi_multi import completion
        with patch("pitzi_nebius.read_key", return_value="fixture-key-not-a-secret"):
            provider = Nebius("fixture", limit=2)
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        question = "Would you prefer pizza, pasta or salad?"
        question_response = json.dumps({"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": question}}]})
        category = {"tool": "show_category", "args": {"category": "pasta"}}
        with patch("pitzi_nebius.HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.side_effect = [question_response.encode(), completion(category).encode()]
            first = self.post("I'm hungry, what would you recommend?")
            self.assertEqual(first["messages"][-1]["content"], question)
            self.assertEqual(first["remaining"], 1)
            self.assertEqual(first["lines"], [])
            second = self.post("mmm pasta")
            self.assertIn("Which pasta would you like?", second["messages"][-1]["content"])
            self.assertIn("Penne Rosa · ₪39.00", second["messages"][-1]["content"])
            self.assertIn("Four Cheese Gnocchi · ₪49.00", second["messages"][-1]["content"])
            self.assertEqual(second["remaining"], 0)
            self.assertEqual(second["lines"], [])
            self.assertIsNone(second["suggestion"])
            body = json.loads(connection.return_value.request.call_args.args[2])
            self.assertEqual(body["messages"][1]["content"], "mmm pasta")
            self.assertEqual({tool["function"]["name"] for tool in body["tools"]},
                             {"show_category", "recommend_items"})
            self.assertNotIn("Dana", json.dumps(body))
            draft = self.post("Penne Rosa please")
            self.assertIsNotNone(draft["suggestion"])
            self.assertEqual(draft["lines"], [])
            cart = self.post(draft["suggestion"], "/apply")
            self.assertEqual(cart["total"], 3900)
            self.assertEqual(connection.return_value.request.call_count, 2)

    def test_recommendations_are_read_only_and_remain_in_selected_category(self):
        from pitzi_nebius import Nebius
        from test_pitzi_multi import completion
        with patch("pitzi_nebius.read_key", return_value="fixture-key-not-a-secret"):
            provider = Nebius("fixture", limit=3)
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        category = {"tool": "show_category", "args": {"category": "pasta"}}
        forbidden = {"tool": "set_quantities", "args": {"items": [{"code": "rosa", "quantity": 2}]}}
        choices = {"tool": "recommend_items", "args": {"codes": ["rosa", "alfredo"]}}
        with patch("pitzi_nebius.HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.side_effect = [completion(category).encode(), completion(forbidden).encode(), completion(choices).encode()]
            first = self.post("What pasta would you recommend?")
            self.assertIn("Penne Rosa", first["messages"][-1]["content"])
            denied = self.post("something creamy")
            self.assertIsNone(denied["suggestion"])
            self.assertEqual(denied["lines"], [])
            recommended = self.post("something creamy")
            self.assertIn("Creamy Mushroom Penne · ₪42.00", recommended["messages"][-1]["content"])
            self.assertIn("Penne Rosa · ₪39.00", recommended["messages"][-1]["content"])
            self.assertIsNone(recommended["suggestion"])
            self.assertEqual(recommended["lines"], [])

    def test_recommendation_dialogue_works_without_provider(self):
        first = self.post("I'm hungry, what would you recommend?")
        self.assertIn("prefer pizza, pasta", first["messages"][-1]["content"])
        pasta = self.post("mmm pasta")
        self.assertIn("Which pasta would you like?", pasta["messages"][-1]["content"])
        self.assertEqual(pasta["lines"], [])

    def test_multi_item_review_apply_and_confirm(self):
        order = "Hey Pitzi, could I have two family pizzas, a Coke and garlic bread please?"
        draft = self.post(order)
        self.assertEqual(draft["lines"], [])
        self.assertIsNone(draft["review_id"])
        self.assertIsNotNone(draft["suggestion"])
        self.assertIn("1 × Garlic Bread", draft["messages"][-1]["content"])
        cart = self.post(draft["suggestion"], "/apply")
        self.assertEqual(cart["total"], 11500)
        self.assertEqual({i["code"]: i["quantity"] for i in cart["lines"]},
                         {"pizza": 2, "cola": 1, "garlic": 1})
        self.assertEqual(len(order_history(self.db, "C001")), 1)
        saved = self.post(cart["review_id"], "/confirm")
        self.assertEqual(saved["receipt"]["total_agorot"], 11500)
        self.assertEqual(saved["lines"], [])
        self.assertEqual(len(order_history(self.db, "C001")), 2)
        self.assertEqual(self.post(draft["suggestion"], "/apply")["lines"], [])

    def test_edit_invalidates_multi_item_suggestion(self):
        proposal = self.post("two family pizzas and a Coke")
        self.assertIsNotNone(proposal["suggestion"])
        self.post("cola 3", "/quantity")
        result = self.post(proposal["suggestion"], "/apply")
        self.assertEqual(result["total"], 3000)
        self.assertEqual(len(result["lines"]), 1)

    def test_chat_studio_first_second_both_and_remove(self):
        self.assertEqual(self.post("I want two Margherita pizzas.")["total"], 9000)
        def edit(text):
            draft = self.post(text)
            self.assertIsNotNone(draft["suggestion"], text)
            return self.post(draft["suggestion"], "/apply")
        edit("Add mushrooms to the first pizza.")
        edit("Add olives to the second pizza.")
        result = edit("Remove mushrooms from the first pizza.")
        self.assertEqual(result["lines"][0]["unit_totals"], [6000, 3800])
        result = edit("Add extra cheese to both pizzas.")
        self.assertEqual(result["lines"][0]["unit_totals"], [7000, 4800])
        question = self.post("Add mushrooms.")
        self.assertIn("Which pizza", question["messages"][-1]["content"])
        self.assertIsNone(question["suggestion"])
        result = edit("Pizza 2")
        self.assertEqual(result["lines"][0]["unit_totals"], [7000, 5600])

    def test_mixed_types_and_panel_stay_in_sync(self):
        self.post("1 family pizza")
        mixed = self.post("1 Greek Pizza")
        self.assertEqual(mixed["pizza_keys"], ["pizza:1", "greek:1"])
        draft = self.post("Add mushrooms to the second pizza")
        self.post("pizza corn left 1", "/topping")
        expired = self.post(draft["suggestion"], "/apply")
        self.assertNotIn("mushrooms", str(expired["lines"]))
        draft = self.post("Add mushrooms to the second pizza")
        cart = self.post(draft["suggestion"], "/apply")
        extras = {i["code"]: i["extras"][0]["code"] for i in cart["lines"]}
        self.assertEqual(extras, {"greek": "mushrooms", "pizza": "corn"})

    def test_model_customization_uses_one_approved_call(self):
        from unittest.mock import Mock
        from test_pitzi_multi import completion
        provider = Mock(model="fixture", remaining=2)
        edits = [{"code": "pizza", "unit": unit, "topping": extra, "side": "full"}
                 for unit, extra in [(1, "mushrooms"), (2, "olives"), (2, "corn")]]
        args = {"items": [{"code": "pizza", "quantity": 2}], "extras": edits}
        request = {"tool": "customize_pizzas", "args": args}
        bad = {"tool": "customize_pizzas", "args": {**args, "extras": edits[1:]}}
        provider.customize.side_effect = [completion(bad), completion(request)]
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        text = "I want two pizzas, one with mushrooms and the other with olives and corn."
        self.assertIsNone(self.post(text)["suggestion"])
        draft = self.post(text)
        self.assertEqual(draft["lines"], [])
        self.assertIsNotNone(draft["suggestion"])
        cart = self.post(draft["suggestion"], "/apply")
        self.assertEqual(cart["lines"][0]["unit_totals"], [6800, 4600])
        self.assertEqual(len(order_history(self.db, "C001")), 1)
        self.assertEqual(self.post(cart["review_id"], "/confirm")["receipt"]["total_agorot"], 11400)
        self.assertEqual(provider.customize.call_count, 2)

    def test_custom_pizzas_and_drinks_in_one_model_proposal(self):
        from pitzi_nebius import Nebius
        from test_pitzi_multi import completion

        with patch("pitzi_nebius.read_key", return_value="fixture-key-not-a-secret"):
            provider = Nebius("fixture", limit=2)
        edits = [{"code": "pizza", "unit": unit, "topping": extra, "side": "full"}
                 for unit, extra in [(1, "mushrooms"), (2, "olives"), (2, "corn")]]
        pizza = {"code": "pizza", "quantity": 2}
        cola = {"code": "cola", "quantity": 2}
        bad = {"tool": "customize_pizzas", "args": {"items": [pizza], "extras": edits}}
        good = {"tool": "customize_pizzas", "args": {"items": [cola, pizza], "extras": edits}}
        text = "I want two pizzas, one with mushrooms and the other with olives and corn and two cokes"
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        with patch.object(provider, "_send", side_effect=[completion(bad), completion(good)]) as send:
            omitted = self.post(text)
            self.assertIsNone(omitted["suggestion"])
            self.assertEqual(omitted["lines"], [])
            draft = self.post(text)
            self.assertIsNotNone(draft["suggestion"])
            self.assertIn("2 × Cola", draft["messages"][-1]["content"])
            self.assertEqual(draft["lines"], [])
            sent_text, _, tools = send.call_args.args
            self.assertIn("two cokes", sent_text)
            properties = tools[0]["function"]["parameters"]["properties"]
            self.assertIn("cola", properties["items"]["items"]["properties"]["code"]["enum"])
            self.assertNotIn("cola", properties["extras"]["items"]["properties"]["code"]["enum"])
            cart = self.post(draft["suggestion"], "/apply")
            self.assertEqual(send.call_count, 2)
        lines = {line["code"]: line for line in cart["lines"]}
        self.assertEqual(lines["cola"]["quantity"], 2)
        self.assertEqual(lines["pizza"]["unit_totals"], [6800, 4600])
        self.assertEqual(cart["total"], 13400)

    def test_offline_custom_pizzas_with_multiple_side_dishes(self):
        text = ("I want two pizzas, one with mushrooms and the other one with olives and corn "
                "and two cokes and one garlic bread")
        draft = self.post(text)
        self.assertIsNotNone(draft["suggestion"])
        cart = self.post(draft["suggestion"], "/apply")
        self.assertEqual({line["code"]: line["quantity"] for line in cart["lines"]},
                         {"pizza": 2, "cola": 2, "garlic": 1})
        self.assertEqual(cart["total"], 14900)
        for unsupported in ("I want two pizzas with mushrooms on the first and olives on the second",
                            text + " and three cola"):
            refused = self.post(unsupported)
            self.assertIsNone(refused["suggestion"])
            self.assertEqual(refused["lines"], cart["lines"])

    def test_half_and_half_pizza_with_drinks_and_typo(self):
        from pitzi_nebius import Nebius
        from test_pitzi_multi import completion

        with patch("pitzi_nebius.read_key", return_value="fixture-key-not-a-secret"):
            provider = Nebius("fixture", limit=1)
        text = "one pizza with half left mushroom hlaf right olives can i get two cokes also?"
        request = {"tool": "customize_pizzas", "args": {
            "items": [{"code": "pizza", "quantity": 1}, {"code": "cola", "quantity": 2}],
            "extras": [{"code": "pizza", "unit": 1, "topping": "mushrooms", "side": "left"},
                       {"code": "pizza", "unit": 1, "topping": "olives", "side": "right"}]}}
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        with patch.object(provider, "_send", return_value=completion(request)) as send:
            draft = self.post(text)
            self.assertIsNotNone(draft["suggestion"])
            self.assertEqual(draft["lines"], [])
            self.assertIn("half right olives", send.call_args.args[0])
            self.assertIn("Mushrooms · left", draft["messages"][-1]["content"])
            self.assertIn("Green olives · right", draft["messages"][-1]["content"])
            cart = self.post(draft["suggestion"], "/apply")
            self.assertEqual(send.call_count, 1)
        lines = {line["code"]: line for line in cart["lines"]}
        self.assertEqual(lines["cola"]["quantity"], 2)
        self.assertEqual({extra["code"]: extra["side"] for extra in lines["pizza"]["extras"]},
                         {"mushrooms": "left", "olives": "right"})
        self.assertEqual(cart["total"], 8800)

    def test_category_question_and_followup_without_model_calls(self):
        from unittest.mock import Mock
        provider = Mock(model="fixture", remaining=0)
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        question = self.post("I want pasta")
        answer = question["messages"][-1]["content"]
        self.assertIn("Which pasta would you like?", answer)
        self.assertIn("Penne Rosa · ₪39.00", answer)
        self.assertIn("Sweet Potato Ravioli · ₪48.00", answer)
        self.assertIsNone(question["suggestion"])
        self.assertEqual(question["lines"], [])
        draft = self.post("Penne Rosa please")
        self.assertIsNotNone(draft["suggestion"])
        self.assertEqual(draft["lines"], [])
        cart = self.post(draft["suggestion"], "/apply")
        self.assertEqual(cart["total"], 3900)
        self.post("I want two pastas")
        draft = self.post("Creamy Mushroom Penne")
        cart = self.post(draft["suggestion"], "/apply")
        self.assertEqual(cart["total"], 12300)
        provider.complete.assert_not_called()
        provider.customize.assert_not_called()

    def test_other_categories_and_category_context_reset(self):
        for question, expected in (
            ("What pizzas do you have?", "Family Margherita"),
            ("I want a salad", "Greek Salad"),
            ("Show me drinks", "Cola"),
            ("I want a dessert", "Tiramisu"),
            ("I want sides", "French Fries"),
            ("I want something from the oven", "Garlic Bread"),
        ):
            state = self.post(question)
            self.assertIn(expected, state["messages"][-1]["content"])
            self.assertIsNone(state["suggestion"])
            self.assertEqual(state["lines"], [])
        self.post("I want pasta")
        self.post("/reset")
        self.assertIsNone(self.post("Penne Rosa")["suggestion"])
        self.post("I want pasta")
        self.post("cola 1", "/quantity")
        self.assertIsNone(self.post("Penne Rosa")["suggestion"])

    def test_followups_use_confirmed_cart_and_ask_before_ambiguous_replacement(self):
        self.post("I want pasta")
        chosen = self.post("Penne Rosa")
        self.post(chosen["suggestion"], "/apply")
        draft = self.post("Actually, make that two.")
        self.assertIsNotNone(draft["suggestion"])
        self.assertEqual(draft["total"], 3900)
        cart = self.post(draft["suggestion"], "/apply")
        self.assertEqual(cart["total"], 7800)
        self.post("cola 1", "/quantity")
        draft = self.post("Add another Coke")
        cart = self.post(draft["suggestion"], "/apply")
        self.assertEqual({line["code"]: line["quantity"] for line in cart["lines"]}, {"rosa": 2, "cola": 2})
        unclear = self.post("Replace my Coke with lemonade")
        self.assertIn("How many", unclear["messages"][-1]["content"])
        self.assertIsNone(unclear["suggestion"])
        draft = self.post("Replace one Coke with lemonade")
        cart = self.post(draft["suggestion"], "/apply")
        self.assertEqual({line["code"]: line["quantity"] for line in cart["lines"]},
                         {"rosa": 2, "cola": 1, "lemonade": 1})
        self.post("/reset")
        unclear = self.post("Actually, make that two.")
        self.assertIsNone(unclear["suggestion"])
        self.assertEqual(unclear["lines"], cart["lines"])

    def test_followup_connector_sends_cart_context_and_rejects_wrong_model_quantity(self):
        from pitzi_nebius import Nebius
        from test_pitzi_multi import completion

        with patch("pitzi_nebius.read_key", return_value="fixture-key-not-a-secret"):
            provider = Nebius("fixture", limit=2)
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        self.post("I want pasta")
        chosen = self.post("Penne Rosa")
        self.post(chosen["suggestion"], "/apply")
        bad = {"tool": "set_quantities", "args": {"items": [{"code": "rosa", "quantity": 3}]}}
        good = {"tool": "set_quantities", "args": {"items": [{"code": "rosa", "quantity": 2}]}}
        with patch("pitzi_nebius.HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.side_effect = [completion(bad).encode(), completion(good).encode()]
            denied = self.post("Actually, make that two.")
            self.assertIsNone(denied["suggestion"])
            self.assertEqual(denied["total"], 3900)
            draft = self.post("Actually, make that two.")
            self.assertIsNotNone(draft["suggestion"])
            self.assertEqual(draft["total"], 3900)
            body = json.loads(connection.return_value.request.call_args.args[2])
            instructions = body["messages"][0]["content"]
            self.assertIn('"cart": {"rosa": 1}', instructions)
            self.assertIn('"focus": "rosa"', instructions)
            self.assertEqual(body["messages"][1]["content"], "actually make that two")
            for private in ("Dana", "C001", "fixture-key-not-a-secret", "Order #", "Which pasta"):
                self.assertNotIn(private, json.dumps(body))
            cart = self.post(draft["suggestion"], "/apply")
            self.assertEqual(connection.return_value.request.call_count, 2)
        self.assertEqual(cart["total"], 7800)
        self.assertEqual(provider.remaining, 0)

    def test_repeated_pizza_phrasing_and_misspelled_gnocchi_reach_provider(self):
        from pitzi_nebius import Nebius
        from test_pitzi_multi import completion

        with patch("pitzi_nebius.read_key", return_value="fixture-key-not-a-secret"):
            provider = Nebius("fixture", limit=2)
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        pizzas = {"tool": "customize_pizzas", "args": {
            "items": [{"code": "pizza", "quantity": 2}],
            "extras": [{"code": "pizza", "unit": 1, "topping": "olives", "side": "full"},
                       {"code": "pizza", "unit": 2, "topping": "mushrooms", "side": "full"}]}}
        gnocchi = {"tool": "set_quantities", "args": {"items": [{"code": "gnocchi", "quantity": 1}]}}
        text = "i want one pizza with olives one pizza with mushrooms"
        with patch("pitzi_nebius.HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.side_effect = [completion(pizzas).encode(), completion(gnocchi).encode()]
            draft = self.post(text)
            self.assertIsNotNone(draft["suggestion"])
            body = json.loads(connection.return_value.request.call_args.args[2])
            self.assertEqual(body["messages"][1]["content"], text)
            cart = self.post(draft["suggestion"], "/apply")
            self.assertEqual([(e["unit"], e["code"]) for e in cart["lines"][0]["extras"]],
                             [(1, "olives"), (2, "mushrooms")])
            draft = self.post("I'm craving 4 cheese nioki tonight")
            self.assertIsNotNone(draft["suggestion"])
            body = json.loads(connection.return_value.request.call_args.args[2])
            self.assertEqual(body["messages"][1]["content"], "i'm craving 4 cheese nioki tonight")
            cart = self.post(draft["suggestion"], "/apply")
            self.assertEqual(connection.return_value.request.call_count, 2)
        self.assertEqual({line["code"]: line["quantity"] for line in cart["lines"]}, {"pizza": 2, "gnocchi": 1})

    def test_topping_offer_and_catalog_question(self):
        first = self.post("What toppings do you have?")
        self.assertIn("Mushrooms · ₪8.00", first["messages"][-1]["content"])
        self.assertEqual(first["lines"], [])
        cart = self.post("one family pizza")
        self.assertIn("Would you like any toppings", cart["messages"][-1]["content"])
        options = self.post("yes please")
        self.assertIn("Green olives", options["messages"][-1]["content"])
        draft = self.post("olives")
        self.assertIsNotNone(draft["suggestion"])
        self.assertEqual(self.post(draft["suggestion"], "/apply")["total"], 6800)

    def test_real_connector_asks_read_only_clarification_for_safe_unparsed_language(self):
        from pitzi_nebius import Nebius
        with patch("pitzi_nebius.read_key", return_value="fixture-key-not-a-secret"):
            provider = Nebius("fixture", limit=1)
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        text = "I am hungry but I don't know what I want"
        question = "Would you like a pizza, pasta or something from our menu?"
        response_data = {"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": question}}]}
        with patch("pitzi_nebius.HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps(response_data).encode()
            state = self.post(text)
            self.assertEqual(state["messages"][-1]["content"], question)
            self.assertIsNone(state["suggestion"])
            self.assertEqual(state["lines"], [])
            body = json.loads(connection.return_value.request.call_args.args[2])
            self.assertNotIn("tools", body)
            self.assertEqual(body["messages"][1]["content"], text.lower())
            connection.return_value.request.assert_called_once()

    def test_flexible_pizza_language_is_interpreted_but_grounded_in_request(self):
        from pitzi_nebius import Nebius
        from test_pitzi_multi import completion
        with patch("pitzi_nebius.read_key", return_value="fixture-key-not-a-secret"):
            provider = Nebius("fixture", limit=2)
        self.server.RequestHandlerClass = presentation(self.db, docker=self.docker, provider=provider)
        items = [{"code": "pizza", "quantity": 2}]
        extras = [{"code": "pizza", "unit": 1, "topping": "olives", "side": "full"},
                  {"code": "pizza", "unit": 2, "topping": "mushrooms", "side": "full"}]
        wrong = {"tool": "customize_pizzas", "args": {"items": items, "extras": extras[:1]}}
        good = {"tool": "customize_pizzas", "args": {"items": items, "extras": extras}}
        text = "I want two pizzas, olives on one and mushrooms on the other"
        with patch("pitzi_nebius.HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.side_effect = [completion(wrong).encode(), completion(good).encode()]
            denied = self.post(text)
            self.assertIsNone(denied["suggestion"])
            self.assertEqual(denied["lines"], [])
            draft = self.post(text)
            self.assertIsNotNone(draft["suggestion"])
            self.assertEqual(draft["lines"], [])
            body = json.loads(connection.return_value.request.call_args.args[2])
            self.assertEqual(body["messages"][1]["content"], "i want two pizzas olives on one and mushrooms on the other")
            cart = self.post(draft["suggestion"], "/apply")
            self.assertEqual(connection.return_value.request.call_count, 2)
        self.assertEqual(cart["total"], 10600)

    def test_invalid_extra_rollback_and_scoping(self):
        from order_service import OrderService
        service = OrderService(self.db, "test-only")
        token = service.start_demo_session("C002")
        args = {"items": [{"code": "pizza", "quantity": 2}], "extras": [
            {"code": "pizza", "unit": 3, "topping": "corn", "side": "full"}]}
        request = {"tool": "customize_pizzas", "args": args}
        self.assertFalse(service.call("test-only", request, session=token)["ok"])
        self.assertEqual(service.review(token), ([], 0))
        args["extras"][0]["unit"] = 1
        args["customer_id"] = "C001"
        self.assertFalse(service.call("test-only", request, session=token)["ok"])
        del args["customer_id"]
        self.assertTrue(service.call("test-only", request, session=token)["ok"])
        self.assertEqual(self.post("")["lines"], [])
