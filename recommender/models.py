import os
import urllib.request
import hashlib
from urllib.parse import quote
from django.db import models
from django.conf import settings


class Product(models.Model):
    asin = models.CharField(max_length=20, unique=True)
    title = models.CharField(max_length=255)
    category = models.CharField(max_length=100, db_index=True)
    brand = models.CharField(max_length=100, blank=True)
    tags = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    rating = models.FloatField(default=4.0)
    review_count = models.IntegerField(default=0)
    popularity_score = models.FloatField(default=0.0)
    image = models.ImageField(upload_to="products/", blank=True, null=True)
    image_url = models.URLField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def ml_text(self):
        return (
            f"{self.title} {self.title} "
            f"{self.category} {self.category} {self.category} "
            f"{self.brand} {self.brand} {self.tags} {self.description}"
        )

    def get_image(self):
        # 1) If an image file was uploaded, use it
        if self.image and self.image.name:
            try:
                return self.image.url
            except ValueError:
                pass

        # 2) If external URL is provided
        if self.image_url:
            return self.image_url

        # 3) Generate/fetch a real image file
        filename = f"real_{self.asin or self.id}.jpg"
        filepath = os.path.join(settings.MEDIA_ROOT, "products", filename)
        
        # If we haven't downloaded it yet, do it now
        if not os.path.exists(filepath):
            os.makedirs(os.path.dirname(filepath), exist_ok=True)
            self._download_real_image(filepath)

        # Return the local media URL
        return f"{settings.MEDIA_URL}products/{filename}"

    def _download_real_image(self, filepath):
        """Downloads a real relevant image based on the product title."""
        search_term = self.title.lower()
        for remove_word in [self.brand.lower(), "essential", "pro", "(", ")", "wireless", "portable"]:
            search_term = search_term.replace(remove_word, "")
        
        search_term = "".join(c for c in search_term if c.isalpha() or c.isspace())
        search_term = search_term.strip().replace(" ", ",")
        
        url = f"https://loremflickr.com/480/320/{search_term},product/all"
        
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    with open(filepath, "wb") as f:
                        f.write(resp.read())
                    return
        except Exception as e:
            print(f"Failed to download image for {self.title}: {e}")

        try:
            fallback_url = f"https://picsum.photos/seed/{self.asin}/480/320"
            req = urllib.request.Request(fallback_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                with open(filepath, "wb") as f:
                    f.write(resp.read())
        except Exception:
            pass

    def get_image_svg(self):
        label = (self.category or "Product")[:18]
        svg = f"""<svg xmlns='http://www.w3.org/2000/svg' width='480' height='320' viewBox='0 0 480 320'>
          <rect width='480' height='320' fill='#1e293b'/>
          <rect x='18' y='18' width='444' height='284' rx='14' fill='#0f172a' stroke='#38bdf8' stroke-width='2'/>
          <text x='240' y='145' fill='#38bdf8' font-family='Arial, sans-serif' font-size='22' font-weight='bold' text-anchor='middle'>{label}</text>
          <text x='240' y='182' fill='#94a3b8' font-family='Arial, sans-serif' font-size='15' text-anchor='middle'>{self.asin}</text>
        </svg>"""
        return "data:image/svg+xml," + quote(svg)

    def __str__(self):
        return f"{self.title} (${self.price})"


# ==========================================
# YOU WERE MISSING THESE TWO MODELS BELOW:
# ==========================================

class InteractionLog(models.Model):
    EVENT_WEIGHTS = {
        "view": 1.0,
        "click": 1.5,
        "cart": 4.0,
        "purchase": 10.0,
    }
    EVENT_CHOICES = [(k, k.capitalize()) for k in EVENT_WEIGHTS]

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="interactions"
    )
    event_type = models.CharField(max_length=20, choices=EVENT_CHOICES, default="view")
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self):
        return f"{self.event_type.upper()} -> {self.product.title}"


class SimulatedOrder(models.Model):
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    ordered_product_ids = models.JSONField(default=list)
    recommended_product_ids = models.JSONField(default=list)
    match_accuracy = models.FloatField(default=0.0)
    behavior_alignment = models.FloatField(default=0.0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]