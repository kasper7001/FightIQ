from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import (
    Fighter,
    Event,
    Fight,
    Result,
    Bet,
    BetSelection,
)


class AccumulatorSettlementTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.user = User.objects.create_user(
            username="automated_test_user",
            password="TemporaryTestPassword123!",
        )

        self.fighter_a = Fighter.objects.create(
            first_name="Fighter",
            last_name="A",
        )

        self.fighter_b = Fighter.objects.create(
            first_name="Fighter",
            last_name="B",
        )

        self.fighter_c = Fighter.objects.create(
            first_name="Fighter",
            last_name="C",
        )

        self.fighter_d = Fighter.objects.create(
            first_name="Fighter",
            last_name="D",
        )

        self.event = Event.objects.create(
            promotion="UFC",
            name="Automated Test Event",
            date=date.today(),
        )

        self.fight_one = Fight.objects.create(
            event=self.event,
            fighter_a=self.fighter_a,
            fighter_b=self.fighter_b,
            fight_order=1,
        )

        self.fight_two = Fight.objects.create(
            event=self.event,
            fighter_a=self.fighter_c,
            fighter_b=self.fighter_d,
            fight_order=2,
        )

        self.bet = Bet.objects.create(
            user=self.user,
            bet_type="ACCA",
            stake_units=Decimal("2.00"),
        )

        self.selection_one = BetSelection.objects.create(
            bet=self.bet,
            fight=self.fight_one,
            market="MONEYLINE",
            selected_fighter=self.fighter_a,
            selection=str(self.fighter_a),
            odds=Decimal("1.80"),
        )

        self.selection_two = BetSelection.objects.create(
            bet=self.bet,
            fight=self.fight_two,
            market="MONEYLINE",
            selected_fighter=self.fighter_c,
            selection=str(self.fighter_c),
            odds=Decimal("2.50"),
        )

    def test_combined_odds(self):
        self.assertEqual(
            self.bet.combined_odds(),
            Decimal("4.50"),
        )

    def test_pending_accumulator(self):
        self.assertEqual(self.bet.status(), "PENDING")
        self.assertIsNone(self.bet.profit_loss())

    def test_all_selections_win(self):
        Result.objects.create(
            fight_id=self.fight_one.id,
            winner=self.fighter_a,
            method="KO_TKO",
        )

        Result.objects.create(
            fight_id=self.fight_two.id,
            winner=self.fighter_c,
            method="DEC",
        )

        self.assertEqual(self.bet.status(), "WON")

        self.assertEqual(
            self.bet.profit_loss(),
            Decimal("7.00"),
        )

    def test_one_selection_loses(self):
        Result.objects.create(
            fight_id=self.fight_one.id,
            winner=self.fighter_b,
            method="DEC",
        )

        self.assertEqual(self.bet.status(), "LOST")

        self.assertEqual(
            self.bet.profit_loss(),
            Decimal("-2.00"),
        )

    def test_one_selection_void(self):
        Result.objects.create(
            fight_id=self.fight_one.id,
            method="NC",
        )

        Result.objects.create(
            fight_id=self.fight_two.id,
            winner=self.fighter_c,
            method="DEC",
        )

        self.assertEqual(self.bet.status(), "WON")

        self.assertEqual(
            self.bet.combined_odds(),
            Decimal("2.50"),
        )

        self.assertEqual(
            self.bet.profit_loss(),
            Decimal("3.00"),
        )

    def test_all_selections_void(self):
        Result.objects.create(
            fight_id=self.fight_one.id,
            method="NC",
        )

        Result.objects.create(
            fight_id=self.fight_two.id,
            method="NC",
        )

        self.assertEqual(self.bet.status(), "VOID")

        self.assertEqual(
            self.bet.profit_loss(),
            Decimal("0.00"),
        )

    def test_result_deletion_resets_selection(self):
        result = Result.objects.create(
            fight_id=self.fight_one.id,
            winner=self.fighter_a,
            method="KO_TKO",
        )

        self.selection_one.refresh_from_db()

        self.assertEqual(
            self.selection_one.outcome,
            "WON",
        )

        result.delete()

        self.selection_one.refresh_from_db()

        self.assertEqual(
            self.selection_one.outcome,
            "PENDING",
        )

    def test_result_correction(self):
        result = Result.objects.create(
            fight_id=self.fight_one.id,
            winner=self.fighter_a,
            method="KO_TKO",
        )

        result.winner = self.fighter_b
        result.save()

        self.selection_one.refresh_from_db()

        self.assertEqual(
            self.selection_one.outcome,
            "LOST",
        )

    def test_pending_accumulator_can_be_modified(self):
        self.assertTrue(self.bet.can_modify())

    def test_partially_settled_accumulator_is_locked(self):
        Result.objects.create(
            fight_id=self.fight_one.id,
            winner=self.fighter_a,
            method="DEC",
        )

        self.assertEqual(self.bet.status(), "PENDING")
        self.assertFalse(self.bet.can_modify())

    def test_partially_settled_accumulator_cannot_be_deleted(self):
        Result.objects.create(
            fight_id=self.fight_one.id,
            winner=self.fighter_a,
            method="DEC",
        )

        self.client.force_login(self.user)

        response = self.client.post(
            reverse(
                "predictions:delete_bet",
                args=[self.bet.id],
            )
        )

        self.assertEqual(response.status_code, 302)

        self.assertTrue(
            Bet.objects.filter(pk=self.bet.id).exists()
        )

    def test_create_accumulator_from_form(self):

        self.client.force_login(self.user)

        initial_count = Bet.objects.count()

        response = self.client.post(
            reverse("predictions:add_accumulator"),
            {
                "stake_units": "2.00",
                "notes": "Automated accumulator",

                "legs-TOTAL_FORMS": "2",
                "legs-INITIAL_FORMS": "0",

                "legs-0-fight": self.fight_one.id,
                "legs-0-market": "MONEYLINE",
                "legs-0-fighter": self.fighter_a.id,
                "legs-0-odds": "1.80",

                "legs-1-fight": self.fight_two.id,
                "legs-1-market": "METHOD",
                "legs-1-fighter": self.fighter_c.id,
                "legs-1-method_pick": "SUB",
                "legs-1-odds": "2.50",
            }
        )

        self.assertRedirects(
            response,
            reverse("predictions:bet_list"),
        )

        self.assertEqual(
            Bet.objects.count(),
            initial_count + 1,
        )

        bet = Bet.objects.get(
            user=self.user,
            notes="Automated accumulator",
        )

        self.assertEqual(bet.bet_type, "ACCA")
        self.assertEqual(bet.selections.count(), 2)
        self.assertEqual(
            bet.combined_odds(),
            Decimal("4.50"),
        )

        self.assertTrue(
            bet.selections.filter(
                market="METHOD",
                method_selection="SUB",
                selected_fighter=self.fighter_c,
            ).exists()
        )


    def test_duplicate_fight_accumulator_rejected(self):

        self.client.force_login(self.user)

        initial_count = Bet.objects.count()

        response = self.client.post(
            reverse("predictions:add_accumulator"),
            {
                "stake_units": "2.00",

                "legs-TOTAL_FORMS": "2",
                "legs-INITIAL_FORMS": "0",

                "legs-0-fight": self.fight_one.id,
                "legs-0-market": "MONEYLINE",
                "legs-0-fighter": self.fighter_a.id,
                "legs-0-odds": "1.80",

                "legs-1-fight": self.fight_one.id,
                "legs-1-market": "MONEYLINE",
                "legs-1-fighter": self.fighter_b.id,
                "legs-1-odds": "2.50",
            }
        )

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            "multiple selections from the same fight",
        )

        self.assertEqual(
            Bet.objects.count(),
            initial_count,
        )


    def test_accumulator_profit_precision(self):

        self.bet.stake_units = Decimal("10.00")
        self.bet.save()

        for selection in self.bet.selections.all():

            selection.odds = Decimal("1.91")
            selection.outcome = "WON"
            selection.save()

        self.assertEqual(
            self.bet.combined_odds(),
            Decimal("3.65"),
        )

        self.assertEqual(
            self.bet.profit_loss(),
            Decimal("26.48"),
        )