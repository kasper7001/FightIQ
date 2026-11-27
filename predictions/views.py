from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.contrib.auth import login
from django.contrib.auth.forms import UserCreationForm
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.contrib import messages
from django.db import transaction

from .models import (
    Event, 
    Fight, 
    Result, 
    HistoricalPick, 
    Prediction, 
    Bet, 
    BetSelection,
)

from .forms import (
    BetForm, 
    SingleBetSelectionForm, 
    UserPredictionForm,
    AccumulatorFormSet,
)

@login_required
def dashboard(request):
    user = request.user

    # -------------------------
    # BETTING STATS
    # -------------------------

    bets = list(
        Bet.objects
        .filter(user=user)
        .prefetch_related(
            "selections",
            "selections__fight",
            "selections__fight__fighter_a",
            "selections__fight__fighter_b",
        )
        .order_by("-placed_at", "-id")
    )

    total_bets = len(bets)

    won_bets = 0
    lost_bets = 0
    pending_bets = 0
    void_bets = 0

    total_profit_loss = Decimal("0.00")

    recent_bet_rows = []

    for bet in bets:
        status = bet.status()
        profit = bet.profit_loss()
        odds = bet.combined_odds()

        if status == "WON":
            won_bets += 1
        elif status == "LOST":
            lost_bets += 1
        elif status == "VOID":
            void_bets += 1
        else:
            pending_bets += 1

        if profit is not None:
            total_profit_loss += profit

        if len(recent_bet_rows) < 5:
            recent_bet_rows.append({
                "bet": bet,
                "status": status,
                "profit": profit,
                "odds": odds,
            })

    settled_bets = won_bets + lost_bets

    bet_win_rate = (
        round((won_bets / settled_bets) * 100, 1)
        if settled_bets
        else 0
    )

    # -------------------------
    # PREDICTION STATS
    # -------------------------

    predictions = list(
        Prediction.objects
        .filter(user=user)
        .select_related(
            "fight",
            "fight__event",
            "fight__fighter_a",
            "fight__fighter_b",
            "fight__result",
            "predicted_winner",
        )
        .order_by("-fight__event__date", "-id")
    )

    prediction_wins = 0
    prediction_losses = 0
    prediction_pending = 0

    recent_predictions = []

    for prediction in predictions:
        outcome = prediction.result_status()

        if outcome == "W":
            prediction_wins += 1
        elif outcome == "L":
            prediction_losses += 1
        else:
            prediction_pending += 1

        if len(recent_predictions) < 5:
            recent_predictions.append({
                "prediction": prediction,
                "outcome": outcome,
            })

    prediction_settled = prediction_wins + prediction_losses

    prediction_accuracy = (
        round(
            (prediction_wins / prediction_settled) * 100,
            1,
        )
        if prediction_settled
        else 0
    )

    # -------------------------
    # UPCOMING EVENTS
    # -------------------------

    upcoming_events = (
        Event.objects
        .filter(
            date__gte=timezone.localdate(),
            status="UPCOMING",
        )
        .prefetch_related("fights")
        .order_by("date")[:5]
    )

    return render(
        request,
        "predictions/dashboard.html",
        {
            "total_bets": total_bets,
            "won_bets": won_bets,
            "lost_bets": lost_bets,
            "pending_bets": pending_bets,
            "void_bets": void_bets,
            "total_profit_loss": total_profit_loss,
            "bet_win_rate": bet_win_rate,

            "total_predictions": len(predictions),
            "prediction_wins": prediction_wins,
            "prediction_losses": prediction_losses,
            "prediction_pending": prediction_pending,
            "prediction_accuracy": prediction_accuracy,

            "recent_bet_rows": recent_bet_rows,
            "recent_predictions": recent_predictions,
            "upcoming_events": upcoming_events,
        },
    )

@login_required
def event_list(request):
    events = (
        Event.objects
        .prefetch_related("fights")
        .order_by("-date")
    )

    return render(
        request,
        "predictions/event_list.html",
        {"events": events},
    )


@login_required
def event_detail(request, event_id):
    event = get_object_or_404(
        Event.objects.prefetch_related(
            "fights",
            "fights__fighter_a",
            "fights__fighter_b",
            "fights__result"
        ),
        id=event_id,
    )

    user_predictions = {
        prediction.fight_id: prediction
        for prediction in (
            Prediction.objects
            .filter(
                user=request.user,
                fight__event=event,
            )
            .select_related("predicted_winner")
        )
    }

    fight_rows = []

    for fight in event.fights.all():
        fight_rows.append({
            "fight": fight,
            "prediction": user_predictions.get(fight.id),
            "has_result": hasattr(fight, "result"),
        })

    return render(
        request,
        "predictions/event_detail.html",
        {
            "event": event,
            "fight_rows": fight_rows,
        },
    )


@login_required
def analytics_dashboard(request):
    selected_promotion = request.GET.get("promotion", "").strip().upper()

    historical_rows = build_historical_pick_rows(
        request.user,
        selected_promotion,
    )

    current_rows = build_current_prediction_rows(
        request.user,
        selected_promotion,
    )

    all_rows = historical_rows + current_rows

    available_promotions = get_available_promotions(request.user)

    context = build_analytics_context(all_rows, current_rows)
    context["selected_promotion"] = selected_promotion
    context["available_promotions"] = available_promotions
    context["historical_count"] = len(historical_rows)
    context["current_count"] = len(current_rows)
    context["current_prediction_rows"] = current_rows[:25]

    return render(request, "predictions/analytics.html", context)


def build_historical_pick_rows(user, selected_promotion=""):
    rows = []

    historical_picks = (
        HistoricalPick.objects
        .filter(user=user)
        .order_by("-date", "-id")
    )

    if selected_promotion:
        historical_picks = historical_picks.filter(promotion__iexact=selected_promotion)

    for pick in historical_picks:
        rows.append({
            "source": "Historical",
            "promotion": pick.promotion,
            "date": pick.date,
            "event_name": pick.event_name or "Unknown Event",
            "fight_name": pick.fight_name or "",
            "pick_name": pick.pick_name or "",
            "bet_type": pick.bet_type or "Unknown",
            "stake": pick.stake,
            "odds": pick.odds,
            "outcome": pick.outcome,
            "profit_loss": pick.profit_loss,
            "predicted_method": "",
            "actual_method": "",
            "method_correct": None,
            "is_current": False,
        })

    return rows


def build_current_prediction_rows(user, selected_promotion=""):
    rows = []

    predictions = (
        Prediction.objects
        .filter(user=user)
        .select_related(
            "fight",
            "fight__event",
            "fight__fighter_a",
            "fight__fighter_b",
            "fight__result",
            "predicted_winner",
        )
        .order_by("-fight__event__date", "-id")
    )

    if selected_promotion:
        predictions = predictions.filter(fight__event__promotion__iexact=selected_promotion)

    for prediction in predictions:
        result = getattr(prediction.fight, "result", None)

        rows.append({
            "source": "FightIQ",
            "promotion": prediction.fight.event.promotion,
            "date": prediction.fight.event.date,
            "event_name": f"{prediction.fight.event.promotion}: {prediction.fight.event.name}",
            "fight_name": str(prediction.fight),
            "pick_name": str(prediction.predicted_winner),
            "bet_type": "Winner Pick",
            "stake": prediction.stake_amount(),
            "odds": prediction.predicted_odds(),
            "outcome": prediction.result_status(),
            "profit_loss": prediction.profit_loss(),
            "predicted_method": prediction.get_method_display(),
            "actual_method": result.get_method_display() if result else "",
            "method_correct": prediction.is_method_correct() if result else None,
            "is_current": True,
        })

    return rows

def get_available_promotions(user):
    historical_promotions = set(
        HistoricalPick.objects
        .exclude(promotion="")
        .values_list("promotion", flat=True)
    )

    current_promotions = set(
        Prediction.objects
        .filter(user=user)
        .exclude(fight__event__promotion="")
        .values_list("fight__event__promotion", flat=True)
    )

    return sorted(historical_promotions | current_promotions)

def build_analytics_context(rows, current_rows):
    total_picks = len(rows)

    settled_rows = [row for row in rows if row["outcome"] in ["W", "L", "R"]]
    win_loss_rows = [row for row in rows if row["outcome"] in ["W", "L"]]

    wins = len([row for row in rows if row["outcome"] == "W"])
    losses = len([row for row in rows if row["outcome"] == "L"])
    refunds = len([row for row in rows if row["outcome"] == "R"])
    pending = len([row for row in rows if row["outcome"] == "P"])

    win_loss_total = wins + losses
    win_rate = round((wins / win_loss_total) * 100, 1) if win_loss_total else 0

    total_profit_loss = sum(
        row["profit_loss"] or Decimal("0.00")
        for row in settled_rows
    )

    odds_values = [
        row["odds"]
        for row in win_loss_rows
        if row["odds"] is not None
    ]

    average_odds = (
        (sum(odds_values) / len(odds_values)).quantize(Decimal("0.01"))
        if odds_values else None
    )

    current_win_loss_rows = [
        row for row in current_rows
        if row["outcome"] in ["W", "L"]
    ]

    current_wins = len([row for row in current_rows if row["outcome"] == "W"])
    current_losses = len([row for row in current_rows if row["outcome"] == "L"])
    method_correct = len([
        row for row in current_rows
        if row["outcome"] == "W" and row["method_correct"] is True
    ])

    current_win_loss_total = current_wins + current_losses

    current_win_rate = (
        round((current_wins / current_win_loss_total) * 100, 1)
        if current_win_loss_total else 0
    )

    method_accuracy = (
        round((method_correct / current_wins) * 100, 1)
        if current_wins else 0
    )

    return {
        "total_picks": total_picks,
        "settled_count": len(settled_rows),
        "wins": wins,
        "losses": losses,
        "refunds": refunds,
        "pending": pending,
        "win_rate": win_rate,
        "total_profit_loss": total_profit_loss,
        "average_odds": average_odds,
        "bet_type_summary": build_bet_type_summary(rows),
        "odds_ranges": build_odds_range_summary(win_loss_rows),
        "top_events": build_event_summary(rows, reverse=True)[:5],
        "worst_events": build_event_summary(rows, reverse=False)[:5],
        "monthly_summary": build_monthly_summary(rows)[:12],
        "current_wins": current_wins,
        "current_losses": current_losses,
        "current_win_rate": current_win_rate,
        "method_correct": method_correct,
        "method_accuracy": method_accuracy,
    }


def build_bet_type_summary(rows):
    grouped = {}

    for row in rows:
        bet_type = row["bet_type"] or "Unknown"

        if bet_type not in grouped:
            grouped[bet_type] = {
                "bet_type": bet_type,
                "total": 0,
                "wins": 0,
                "losses": 0,
                "refunds": 0,
                "profit": Decimal("0.00"),
            }

        grouped[bet_type]["total"] += 1

        if row["outcome"] == "W":
            grouped[bet_type]["wins"] += 1

        if row["outcome"] == "L":
            grouped[bet_type]["losses"] += 1

        if row["outcome"] == "R":
            grouped[bet_type]["refunds"] += 1

        grouped[bet_type]["profit"] += row["profit_loss"] or Decimal("0.00")

    summary = []

    for data in grouped.values():
        decisions = data["wins"] + data["losses"]
        data["win_rate"] = round((data["wins"] / decisions) * 100, 1) if decisions else 0
        summary.append(data)

    return sorted(summary, key=lambda item: item["total"], reverse=True)


def build_event_summary(rows, reverse):
    grouped = {}

    for row in rows:
        event_name = row["event_name"] or "Unknown Event"

        if event_name not in grouped:
            grouped[event_name] = {
                "event_name": event_name,
                "total": 0,
                "wins": 0,
                "losses": 0,
                "profit": Decimal("0.00"),
            }

        grouped[event_name]["total"] += 1

        if row["outcome"] == "W":
            grouped[event_name]["wins"] += 1

        if row["outcome"] == "L":
            grouped[event_name]["losses"] += 1

        grouped[event_name]["profit"] += row["profit_loss"] or Decimal("0.00")

    return sorted(
        grouped.values(),
        key=lambda item: item["profit"],
        reverse=reverse,
    )

def populate_single_bet_selection(selection, cleaned_data):
    fighter = cleaned_data.get("fighter")
    method_pick = cleaned_data.get("method_pick")
    distance_pick = cleaned_data.get("distance_pick")

    if selection.market == "MONEYLINE":
        selection.selected_fighter = fighter
        selection.method_selection = ""
        selection.distance_selection = ""
        selection.selection = str(fighter)

    elif selection.market == "METHOD":
        selection.selected_fighter = fighter
        selection.method_selection = method_pick
        selection.distance_selection = ""

        method_name = dict(
            BetSelection.METHOD_SELECTION_CHOICES
        ).get(method_pick, method_pick)

        selection.selection = f"{fighter} by {method_name}"

    elif selection.market == "DISTANCE":
        selection.selected_fighter = None
        selection.method_selection = ""
        selection.distance_selection = distance_pick

        distance_name = dict(
            BetSelection.DISTANCE_SELECTION_CHOICES
        ).get(distance_pick, distance_pick)

        selection.selection = distance_name

    return selection


def build_monthly_summary(rows):
    grouped = {}

    for row in rows:
        if not row["date"]:
            continue

        month = row["date"].replace(day=1)

        if month not in grouped:
            grouped[month] = {
                "month": month,
                "total": 0,
                "wins": 0,
                "losses": 0,
                "refunds": 0,
                "profit": Decimal("0.00"),
            }

        grouped[month]["total"] += 1

        if row["outcome"] == "W":
            grouped[month]["wins"] += 1

        if row["outcome"] == "L":
            grouped[month]["losses"] += 1

        if row["outcome"] == "R":
            grouped[month]["refunds"] += 1

        grouped[month]["profit"] += row["profit_loss"] or Decimal("0.00")

    return sorted(
        grouped.values(),
        key=lambda item: item["month"],
        reverse=True,
    )


def build_odds_range_summary(rows):
    buckets = {
        "Under 1.50": {
            "total": 0,
            "wins": 0,
            "losses": 0,
            "profit": Decimal("0.00"),
        },
        "1.50 to 1.99": {
            "total": 0,
            "wins": 0,
            "losses": 0,
            "profit": Decimal("0.00"),
        },
        "2.00 to 2.99": {
            "total": 0,
            "wins": 0,
            "losses": 0,
            "profit": Decimal("0.00"),
        },
        "3.00+": {
            "total": 0,
            "wins": 0,
            "losses": 0,
            "profit": Decimal("0.00"),
        },
    }

    for row in rows:
        odds = row["odds"]

        if odds is None:
            continue

        if odds < Decimal("1.50"):
            label = "Under 1.50"
        elif odds < Decimal("2.00"):
            label = "1.50 to 1.99"
        elif odds < Decimal("3.00"):
            label = "2.00 to 2.99"
        else:
            label = "3.00+"

        buckets[label]["total"] += 1

        if row["outcome"] == "W":
            buckets[label]["wins"] += 1

        if row["outcome"] == "L":
            buckets[label]["losses"] += 1

        buckets[label]["profit"] += row["profit_loss"] or Decimal("0.00")

    summary = []

    for label, data in buckets.items():
        decisions = data["wins"] + data["losses"]
        win_rate = round((data["wins"] / decisions) * 100, 1) if decisions else 0

        summary.append({
            "label": label,
            "total": data["total"],
            "wins": data["wins"],
            "losses": data["losses"],
            "win_rate": win_rate,
            "profit": data["profit"],
        })

    return summary


@login_required
def fight_fighters_api(request, fight_id):
    fight = get_object_or_404(
        Fight.objects.select_related("fighter_a", "fighter_b"),
        id=fight_id,
    )

    fighters = [
        {
            "id": fight.fighter_a.id,
            "name": str(fight.fighter_a),
        },
        {
            "id": fight.fighter_b.id,
            "name": str(fight.fighter_b),
        },
    ]

    return JsonResponse({"fighters": fighters})

def register(request):
    if request.user.is_authenticated:
        return redirect("predictions:event_list")

    if request.method == "POST":
        form = UserCreationForm(request.POST)

        if form.is_valid():
            user = form.save()
            login(request, user)

            return redirect("predictions:event_list")
    else:
        form = UserCreationForm()

    return render(
        request,
        "registration/register.html",
        {"form": form},
    )

@login_required
def bet_list(request):
    bets = list(
        Bet.objects
        .filter(user=request.user)
        .prefetch_related(
            "selections",
            "selections__fight",
            "selections__fight__fighter_a",
            "selections__fight__fighter_b",
        )
        .order_by("-placed_at", "-id")
    )

    total_bets = len(bets)
    won_bets = 0
    lost_bets = 0
    pending_bets = 0
    void_bets = 0

    total_profit_loss = Decimal("0.00")

    for bet in bets:
        status = bet.status()

        if status == "WON":
            won_bets += 1
        elif status == "LOST":
            lost_bets += 1
        elif status == "VOID":
            void_bets += 1
        else:
            pending_bets += 1

        profit = bet.profit_loss()

        if profit is not None:
            total_profit_loss += profit

    settled_decisions = won_bets + lost_bets

    win_rate = (
        round((won_bets / settled_decisions) * 100, 1)
        if settled_decisions
        else 0
    )

    return render(
        request,
        "predictions/bet_list.html",
        {
            "bets": bets,
            "total_bets": total_bets,
            "won_bets": won_bets,
            "lost_bets": lost_bets,
            "pending_bets": pending_bets,
            "void_bets": void_bets,
            "total_profit_loss": total_profit_loss,
            "win_rate": win_rate,
        },
    )


@login_required
def add_bet(request):
    if request.method == "POST":
        bet_form = BetForm(request.POST)
        selection_form = SingleBetSelectionForm(request.POST)

        if bet_form.is_valid() and selection_form.is_valid():
            bet = bet_form.save(commit=False)

            bet.user = request.user
            bet.bet_type = "SINGLE"
            bet.save()

            selection = selection_form.save(commit=False)

            fighter = selection_form.cleaned_data.get("fighter")
            method_pick = selection_form.cleaned_data.get("method_pick")
            distance_pick = selection_form.cleaned_data.get("distance_pick")

            selection.bet = bet
            selection.outcome = "PENDING"

            selection = populate_single_bet_selection(
                selection,
                selection_form.cleaned_data,
            )

            selection.save()

            return redirect("predictions:bet_list")

    else:
        bet_form = BetForm(
            initial={
                "stake_units": Decimal("1.00"),
            }
        )

        selection_form = SingleBetSelectionForm()

    return render(
        request,
        "predictions/add_bet.html",
        {
            "bet_form": bet_form,
            "selection_form": selection_form,
        },
    )

@login_required
def add_accumulator(request):

    if request.method == "POST":

        bet_form = BetForm(request.POST)

        formset = AccumulatorFormSet(
            request.POST,
            prefix="legs",
        )

        bet_valid = bet_form.is_valid()
        selections_valid = formset.is_valid()

        if bet_valid and selections_valid:

            with transaction.atomic():

                bet = bet_form.save(commit=False)

                bet.user = request.user
                bet.bet_type = "ACCA"

                bet.save()

                for form in formset.forms:

                    if not form.cleaned_data:
                        continue

                    selection = form.save(commit=False)

                    selection.bet = bet
                    selection.outcome = "PENDING"

                    selection = populate_single_bet_selection(
                        selection,
                        form.cleaned_data,
                    )

                    selection.save()

            messages.success(
                request,
                "Your accumulator has been saved."
            )

            return redirect("predictions:bet_list")

    else:

        bet_form = BetForm(
            initial={
                "stake_units": Decimal("1.00"),
            }
        )

        formset = AccumulatorFormSet(
            prefix="legs",
        )

    return render(
        request,
        "predictions/add_accumulator.html",
        {
            "bet_form": bet_form,
            "formset": formset,
        },
    )

@login_required
def manage_prediction(request, fight_id):
    fight = get_object_or_404(
        Fight.objects.select_related(
            "event",
            "fighter_a",
            "fighter_b",
        ),
        id=fight_id,
    )

    prediction = Prediction.objects.filter(
        user=request.user,
        fight=fight,
    ).first()

    # Lock predictions once an official result exists.
    try:
        fight.result
        result_exists = True
    except Result.DoesNotExist:
        result_exists = False

    if result_exists:
        messages.error(
            request,
            "Predictions are locked because this fight already has a result."
        )

        return redirect(
            "predictions:event_detail",
            event_id=fight.event_id,
        )

    if request.method == "POST":
        form = UserPredictionForm(
            request.POST,
            instance=prediction,
            fight=fight,
        )

        if form.is_valid():
            prediction = form.save(commit=False)

            prediction.user = request.user
            prediction.fight = fight

            prediction.save()

            messages.success(
                request,
                "Your prediction has been saved."
            )

            return redirect(
                "predictions:event_detail",
                event_id=fight.event_id,
            )

    else:
        form = UserPredictionForm(
            instance=prediction,
            fight=fight,
        )

    return render(
        request,
        "predictions/manage_prediction.html",
        {
            "fight": fight,
            "prediction": prediction,
            "form": form,
        },
    )

@login_required
def edit_bet(request, bet_id):
    bet = get_object_or_404(
        Bet,
        id=bet_id,
        user=request.user,
    )

    if bet.bet_type != "SINGLE":
        messages.error(
            request,
            "Only single bets can currently be edited here."
        )
        return redirect("predictions:bet_list")

    if not bet.can_modify():
        messages.error(
            request,
            "Bets cannot be edited once any selection has settled."
        )
        return redirect("predictions:bet_list")

    selection = bet.selections.first()

    if not selection:
        messages.error(
            request,
            "This bet does not contain a selection."
        )
        return redirect("predictions:bet_list")

    if request.method == "POST":
        bet_form = BetForm(
            request.POST,
            instance=bet,
        )

        selection_form = SingleBetSelectionForm(
            request.POST,
            instance=selection,
        )

        if bet_form.is_valid() and selection_form.is_valid():
            with transaction.atomic():
                bet = bet_form.save()

                selection = selection_form.save(commit=False)

                selection.bet = bet
                selection.outcome = "PENDING"

                selection = populate_single_bet_selection(
                    selection,
                    selection_form.cleaned_data,
                )

                selection.save()

            messages.success(
                request,
                "Your bet has been updated."
            )

            return redirect("predictions:bet_list")

    else:
        bet_form = BetForm(instance=bet)

        selection_form = SingleBetSelectionForm(
            instance=selection,
        )

    return render(
        request,
        "predictions/edit_bet.html",
        {
            "bet": bet,
            "bet_form": bet_form,
            "selection_form": selection_form,
        },
    )

@login_required
def delete_bet(request, bet_id):
    bet = get_object_or_404(
        Bet,
        id=bet_id,
        user=request.user,
    )

    if not bet.can_modify():
        messages.error(
            request,
            "Bets cannot be deleted once any selection has settled."
        )
        return redirect("predictions:bet_list")

    if request.method == "POST":
        bet.delete()

        messages.success(
            request,
            "Your bet has been deleted."
        )

        return redirect("predictions:bet_list")

    return render(
        request,
        "predictions/delete_bet.html",
        {
            "bet": bet,
        },
    )
