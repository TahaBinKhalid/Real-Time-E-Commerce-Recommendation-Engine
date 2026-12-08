import os
import django
import random
from datetime import datetime, timedelta

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "amazon_engine.settings")
django.setup()

from recommender.models import Product, InteractionLog
from django.utils import timezone

print("Fetching 500 unique products...")
products = list(Product.objects.all())
if not products:
    print("❌ No products found! Run the import script first.")
    exit()

print(f"Found {len(products)} products. Generating realistic historical data...")

# 1. Clear old logs
InteractionLog.objects.all().delete()

# 2. Group products by category so we can simulate "users who bought X also bought Y"
from collections import defaultdict
by_category = defaultdict(list)
for p in products:
    by_category[p.category].append(p)

categories = list(by_category.keys())

# 3. Generate 2000 user sessions
total_interactions = 0
session_count = 2000

for i in range(session_count):
    # Pick a random "theme" category for this user session
    main_cat = random.choice(categories)
    category_products = by_category[main_cat]
    
    # A session has 3 to 8 interactions (views, clicks, carts, purchases)
    session_length = random.randint(3, 8)
    
    # 80% chance the user sticks to their main category, 20% chance they explore
    for _ in range(session_length):
        if random.random() < 0.8:
            product = random.choice(category_products)
        else:
            other_cat = random.choice(categories)
            product = random.choice(by_category[other_cat])
        
        # Determine the event type (most people view, few purchase)
        event_roll = random.random()
        if event_roll < 0.75:
            event = "view"
        elif event_roll < 0.90:
            event = "click"
        elif event_roll < 0.97:
            event = "cart"
        else:
            event = "purchase"
        
        # Simulate timestamp: Random time in the last 30 days
        days_ago = random.uniform(0, 30)
        hours_ago = random.uniform(0, 24)
        timestamp = timezone.now() - timedelta(days=days_ago, hours=hours_ago)
        
        InteractionLog.objects.create(
            product=product,
            event_type=event,
            timestamp=timestamp
        )
        total_interactions += 1
        
    if (i + 1) % 500 == 0:
        print(f"  Processed {i+1} sessions...")

print(f"✅ Generated {total_interactions} realistic interactions across {session_count} sessions.")
print("Now refresh your ML Lab page to see the new Historical Data!")