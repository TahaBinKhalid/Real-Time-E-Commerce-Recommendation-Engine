import json
from decimal import Decimal
import random
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.views.decorators.http import require_POST
from django.db.models import Count

from .models import Product, InteractionLog, SimulatedOrder
from .engine import engine


def _get_cart_items(request):
    cart = request.session.get("cart", {})
    if not cart:
        return [], Decimal("0.00")
    product_ids = [int(pid) for pid in cart.keys()]
    products_map = Product.objects.in_bulk(product_ids)
    items = []
    total = Decimal("0.00")
    for pid_str, qty in cart.items():
        prod = products_map.get(int(pid_str))
        if prod and qty > 0:
            line_total = prod.price * qty
            total += line_total
            items.append({"product": prod, "qty": qty, "line_total": line_total})
    return items, total

def _cart_count(request):
    return sum(request.session.get("cart", {}).values())


def dashboard(request):
    selected_category = request.GET.get("category", "").strip()
    products_qs = Product.objects.all().order_by("id")
    if selected_category:
        products_qs = products_qs.filter(category=selected_category)

    categories = Product.objects.values_list("category", flat=True).distinct().order_by("category")
    recommendations = engine.get_recommendations(top_n=8)
    alignment = engine.evaluate_alignment(recommendations)
    recent_logs = InteractionLog.objects.select_related("product")[:12]
    cart_items, cart_total = _get_cart_items(request)

    return render(request, "recommender/dashboard.html", {
        "products": products_qs[:24],
        "total_products": Product.objects.count(),
        "categories": categories,
        "selected_category": selected_category,
        "recommendations": recommendations,
        "alignment": alignment,
        "recent_logs": recent_logs,
        "cart_items": cart_items,
        "cart_total": cart_total,
        "cart_count": _cart_count(request),
        "best_model_name": engine.best_model_name,
    })


def product_detail(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    InteractionLog.objects.create(product=product, event_type="view")

    similar_products, analysis_summary = engine.get_similar_products_with_analysis(product.id, top_n=6)
    collab_products = engine.get_collaborative_recommendations(product.id, top_n=6)
    personal_recs = engine.get_recommendations(top_n=6)
    alignment = engine.evaluate_alignment(personal_recs)
    cart_items, cart_total = _get_cart_items(request)

    return render(request, "recommender/product_detail.html", {
        "product": product,
        "similar_products": similar_products,
        "collaborative_products": collab_products,
        "analysis_summary": analysis_summary,
        "personal_recs": personal_recs,
        "alignment": alignment,
        "cart_items": cart_items,
        "cart_total": cart_total,
        "cart_count": _cart_count(request),
    })


@require_POST
def log_interaction(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    event_type = request.POST.get("event_type", "view")
    if event_type not in InteractionLog.EVENT_WEIGHTS:
        event_type = "view"

    InteractionLog.objects.create(product=product, event_type=event_type)

    if event_type == "cart":
        cart = request.session.get("cart", {})
        key = str(product.id)
        cart[key] = cart.get(key, 0) + 1
        request.session["cart"] = cart
        product.popularity_score += 0.25
        product.save(update_fields=["popularity_score"])
    elif event_type == "purchase":
        product.popularity_score += 1.0
        product.save(update_fields=["popularity_score"])

    recs = engine.get_recommendations(top_n=8)
    alignment = engine.evaluate_alignment(recs)

    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({
            "logged": {"product": product.title, "event": event_type},
            "alignment": alignment,
            "recommendations": [
                {
                    "id": r["product"].id, "title": r["product"].title,
                    "category": r["product"].category, "price": str(r["product"].price),
                    "score": r["score"], "reason": r["reason"], "image": r["product"].get_image(),
                } for r in recs
            ],
        })
    return redirect("recommender:dashboard")


@require_POST
def add_to_cart(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    cart = request.session.get("cart", {})
    key = str(product.id)
    cart[key] = cart.get(key, 0) + 1
    request.session["cart"] = cart

    InteractionLog.objects.create(product=product, event_type="cart")
    product.popularity_score += 0.25
    product.save(update_fields=["popularity_score"])

    return redirect(request.META.get("HTTP_REFERER") or "recommender:checkout")


def checkout_view(request):
    cart_items, cart_total = _get_cart_items(request)
    sample_products = Product.objects.order_by("id")[:12]
    last_order_data = request.session.get("last_order_summary")
    similar_bought = []

    if last_order_data and last_order_data.get("ordered_ids"):
        similar_bought = engine.get_similar_to_bought(last_order_data["ordered_ids"], top_n=6)

    return render(request, "recommender/checkout.html", {
        "cart_items": cart_items, "cart_total": cart_total,
        "sample_products": sample_products, "last_order": last_order_data,
        "similar_bought": similar_bought, "cart_count": _cart_count(request),
    })


@require_POST
def confirm_order(request):
    cart_items, cart_total = _get_cart_items(request)
    if not cart_items:
        fallback = Product.objects.order_by("-popularity_score").first()
        if not fallback:
            return JsonResponse({"error": "No products available"}, status=400)
        cart_items = [{"product": fallback, "qty": 1, "line_total": fallback.price}]
        cart_total = fallback.price

    ordered_products = []
    ordered_ids = []
    for item in cart_items:
        prod = item["product"]
        qty = item["qty"]
        ordered_ids.append(prod.id)
        for _ in range(min(qty, 3)):
            InteractionLog.objects.create(product=prod, event_type="purchase")
        prod.popularity_score += 1.0 * qty
        prod.save(update_fields=["popularity_score"])
        ordered_products.append({
            "id": prod.id, "title": prod.title, "category": prod.category,
            "brand": prod.brand, "price": str(prod.price), "qty": qty,
            "line_total": str(item["line_total"]), "image": prod.get_image(),
        })

    request.session["cart"] = {}
    new_recs = engine.get_recommendations(top_n=6)
    similar_bought = engine.get_similar_to_bought(ordered_ids, top_n=6)
    alignment = engine.evaluate_alignment(new_recs)

    SimulatedOrder.objects.create(
        total_amount=cart_total, ordered_product_ids=ordered_ids,
        recommended_product_ids=[r["product"].id for r in new_recs],
        match_accuracy=alignment["match_accuracy"], behavior_alignment=alignment["behavior_alignment"],
    )

    request.session["last_order_summary"] = {
        "total_amount": str(cart_total), "ordered_ids": ordered_ids,
        "ordered_products": ordered_products, "match_accuracy": alignment["match_accuracy"],
        "behavior_alignment": alignment["behavior_alignment"], "summary": alignment["summary"],
    }

    return JsonResponse({
        "status": "confirmed_simulated", "note": "Simulated order confirmed.",
        "total_amount": str(cart_total), "ordered_products": ordered_products,
        "recommended_products": [
            {"id": r["product"].id, "title": r["product"].title, "category": r["product"].category,
             "brand": r["product"].brand, "price": str(r["product"].price), "score": r["score"],
             "reason": r["reason"], "image": r["product"].get_image()} for r in new_recs
        ],
        "similar_to_bought": [
            {"id": s["product"].id, "title": s["product"].title, "category": s["product"].category,
             "price": str(s["product"].price), "similarity_pct": s["similarity_pct"], "image": s["product"].get_image()} for s in similar_bought
        ],
        "metrics": alignment,
    })


def trends(request):
    # Get top trending products from engine
    top_products = engine.get_trending_products(top_n=15)
    
    # Add a temporary "velocity" property to each product for display
    for p in top_products:
        # In a real system, you'd query InteractionLog for the velocity
        # For this demo, we'll use a simulated velocity from the engine
        p.trend_velocity = round(random.uniform(1.2, 4.5), 1)

    # 1. Fetch category interaction counts for the last hour
    from django.utils import timezone
    from datetime import timedelta
    from django.db.models import Count
    
    one_hour_ago = timezone.now() - timedelta(hours=1)
    cat_counts = (
        InteractionLog.objects.filter(timestamp__gte=one_hour_ago)
        .values("product__category")
        .annotate(c=Count("id"))
        .order_by("-c")[:6]
    )
    
    trend_cats = {
        "labels": [c["product__category"] for c in cat_counts] or ["General"],
        "values": [c["c"] for c in cat_counts] or [1],
    }
    
    # 2. Log a view for the page itself (optional)
    return render(request, "recommender/trends.html", {
        "top_products": top_products,
        "trend_category_json": json.dumps(trend_cats),
        "cart_count": _cart_count(request),
    })

def evaluation(request):
    engine.ensure_fitted()
    selected_id = request.GET.get("product_id")
    sample_product = Product.objects.filter(id=selected_id).first() if selected_id else Product.objects.first()
    
    similar, summary = (
        engine.get_similar_products_with_analysis(sample_product.id, top_n=6)
        if sample_product else ([], {})
    )
    recs = engine.get_recommendations(top_n=8)
    models = engine.model_benchmark
    models_json = json.dumps(models)

    return render(request, "recommender/evaluation.html", {
        "all_products": Product.objects.all().order_by("id"),
        "total_products": Product.objects.count(),
        "total_interactions": InteractionLog.objects.count(),
        "sample_product": sample_product,
        "similar_products": similar, "analysis_summary": summary,
        "models": models, "models_json": models_json,
        "best_model_name": engine.best_model_name,
        "recommendations": recs, "cart_count": _cart_count(request),
    })


def analytics(request):
    recs = engine.get_recommendations(top_n=10)
    alignment = engine.evaluate_alignment(recs)
    kpis = engine.get_commercial_kpis()
    recent_orders = SimulatedOrder.objects.all()[:8]
    recent_logs = list(InteractionLog.objects.select_related("product")[:15])

    # 1. Engagement Funnel
    funnel = {
        "labels": ["Views", "Clicks", "Add-to-Cart", "Purchases"],
        "values": [
            kpis.get("total_views", 0), 
            InteractionLog.objects.filter(event_type="click").count(), 
            kpis.get("total_carts", 0), 
            kpis.get("total_purchases", 0)
        ],
    }
    
    # 2. Category Affinity
    cat_counts = list(InteractionLog.objects.values("product__category").annotate(c=Count("id")).order_by("-c")[:7])
    category = {
        "labels": [c["product__category"] for c in cat_counts] or ["General"],
        "values": [c["c"] for c in cat_counts] or [1],
    }

    # 3. Add AB Test Results for the dashboard
    ab_test = engine.get_ab_test_results(request.session)

    return render(request, "recommender/analytics.html", {
        "recommendations": recs, "alignment": alignment, "kpis": kpis,
        "recent_orders": recent_orders, "recent_logs": recent_logs,
        "models": engine.model_benchmark, "best_model_name": engine.best_model_name,
        "funnel_json": json.dumps(funnel), "category_json": json.dumps(category),
        "ab_test": ab_test, # <--- Added this
        "cart_count": _cart_count(request),
    })

def analytics_summary_api(request):
    engine.ensure_fitted()
    recs = engine.get_recommendations(top_n=6)
    alignment = engine.evaluate_alignment(recs)
    kpis = engine.get_commercial_kpis()
    logs = list(InteractionLog.objects.select_related("product")[:12])

    return JsonResponse({
        "kpis": kpis, "alignment": alignment, "best_model": engine.best_model_name,
        "models": engine.model_benchmark,
        "timeline": [{"event": l.event_type.upper(), "product": l.product.title, "category": l.product.category, "time": l.timestamp.strftime("%H:%M:%S")} for l in logs],
        "top_recs": [{"id": r["product"].id, "title": r["product"].title, "category": r["product"].category, "score": r["score"], "price": str(r["product"].price), "image": r["product"].get_image()} for r in recs],
    })


def about_dataset(request):
    engine.ensure_fitted()
    return render(request, "recommender/about.html", {
        "dataset": engine.dataset_info, "models": engine.model_benchmark,
        "best_model_name": engine.best_model_name,
        "event_weights": InteractionLog.EVENT_WEIGHTS, "cart_count": _cart_count(request),
    })


def ml_lab(request):
    engine.ensure_fitted()
    
    # 1. Train the historical model (this pulls from InteractionLog)
    historical_stats = engine.train_historical_model()
    
    # 2. Get the offline recommendations based on history
    historical_recs = engine.get_historical_recommendations(top_n=8)
    
    return render(request, "recommender/ml_lab.html", {
        "ndcg": engine.get_ndcg_evaluation(),
        "ab_test": engine.get_ab_test_results(request.session),
        "mmr_recs": engine.get_mmr_recommendations(top_n=6),
        "context_recs": engine.get_context_aware_recommendations(top_n=6),
        "hybrid": engine.get_hybrid_ranker_explanation(),
        "cold_start": engine.get_cold_start_stats(),
        "models": engine.model_benchmark,
        "historical_stats": historical_stats,      # <--- New
        "historical_recs": historical_recs,        # <--- New
        "cart_count": _cart_count(request),
    })