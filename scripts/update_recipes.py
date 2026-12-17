import csv
import io
import json
import re
import string
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_FILE = ROOT / "recipes.json"

# Set to None to include all ~6,800 Indian recipes (warning: makes recipes.json ~8MB)
MAX_INDIAN_RECIPES = 300

HEADERS = {"User-Agent": "GlobalRecipeHubUpdater/2.0"}

INDIAN_CSV_MIRRORS = [
    "https://raw.githubusercontent.com/sunn-e/dumy-dataset/main/IndianFoodDatasetCSV.csv",
    "https://raw.githubusercontent.com/sunn-e/dumy-dataset/master/IndianFoodDatasetCSV.csv",
    "https://raw.githubusercontent.com/RIT-INDIA/Recipe-Suggestion-App-/master/IndianFoodDatasetCSV.csv",
    "https://raw.githubusercontent.com/RIT-INDIA/Recipe-Suggestion-App-/main/IndianFoodDatasetCSV.csv",
]

NON_VEG_CATEGORIES = {"beef", "chicken", "lamb", "pork", "seafood", "goat"}
VEG_CATEGORIES = {"vegetarian", "vegan", "dessert"}
NON_VEG_KEYWORDS = [
    "chicken", "beef", "pork", "lamb", "mutton", "goat", "fish", "salmon", "tuna",
    "prawn", "prawns", "shrimp", "crab", "lobster", "bacon", "ham", "sausage",
    "turkey", "duck", "veal", "venison", "anchovy", "sardine", "mackerel", "cod",
    "clam", "mussel", "oyster", "squid", "chorizo", "pepperoni", "salami", "steak",
    "meatball", "mince", "keema", "kheema", "egg", "eggs", "omelette", "frittata",
    "oyster sauce", "fish sauce", "worcestershire", "gelatin", "chicken stock", "beef stock",
]

# Fallback photos for Indian recipes that don't have an image URL in the CSV
INDIAN_FALLBACK_IMAGES = {
    "veg": [
        "https://images.unsplash.com/photo-1631452180519-c014fe946bc7?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1668236543090-82eba5ee5976?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1546833999-b9f581a1996d?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1606491956689-2ea866880c84?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1589301760014-d929f3979dbc?auto=format&fit=crop&w=900&q=80",
    ],
    "nonveg": [
        "https://images.unsplash.com/photo-1603894584373-5ac82b2ae398?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1589302168068-964664d93dc0?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1545247181-516773cae754?auto=format&fit=crop&w=900&q=80",
        "https://images.unsplash.com/photo-1626500155537-93690c24099e?auto=format&fit=crop&w=900&q=80",
    ],
}


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_json(url: str):
    return json.loads(fetch_text(url))


def has_non_veg_keyword(text: str) -> bool:
    t = text.lower()
    for kw in NON_VEG_KEYWORDS:
        if re.search(rf"\b{re.escape(kw)}\b", t):
            if kw == "egg" and re.search(r"\beggplant\b", t):
                continue
            return True
    return False


def classify_veg(title: str, category: str, ingredients: list, veg_ids: set, meal_id: str = "") -> bool:
    if meal_id and meal_id in veg_ids:
        return True
    cat = (category or "").lower().strip()
    if cat in NON_VEG_CATEGORIES or "non vegeterian" in cat or "non vegetarian" in cat or "eggetarian" in cat:
        return False
    if has_non_veg_keyword(title):
        return False
    ing_blob = " ".join(i.get("item", "") for i in ingredients)
    if has_non_veg_keyword(ing_blob):
        return False
    if cat in VEG_CATEGORIES or "vegetarian" in cat or "vegan" in cat:
        return True
    return True


def parse_measure(raw: str):
    clean = (raw or "").strip()
    m = re.match(r"^(\d+(?:\.\d+)?|\d+/\d+)\s*(g|kg|ml|l|oz|lb|cup|cups|tbsp|tsp|pcs)?(.*)$", clean, re.I)
    if m:
        num_str, unit, rest = m.group(1), (m.group(2) or "").lower(), (m.group(3) or "").strip()
        try:
            amt = float(num_str.split("/")[0]) / float(num_str.split("/")[1]) if "/" in num_str else float(num_str)
            return {"amount": round(amt, 2), "unit": unit or rest, "rawMeasure": clean}
        except (ValueError, ZeroDivisionError):
            pass
    return {"amount": None, "unit": "", "rawMeasure": clean or "To taste"}


def extract_steps(raw_text: str):
    text = (raw_text or "").replace("\r\n", "\n").strip()
    parts = [re.sub(r"^step\s*\d+[:.)\-\s]*", "", s, flags=re.I).strip() for s in re.split(r"\n+", text)]
    parts = [p for p in parts if len(p) > 6]
    if len(parts) <= 1 and len(text) > 120:
        parts = [p.strip() for p in re.split(r"(?<=\.)\s+", text) if len(p.strip()) > 6]
    steps = []
    for p in parts:
        tm = re.search(r"\b(\d{1,2})\s*(?:min|mins|minute|minutes)\b", p, re.I)
        steps.append({"text": p, "timerMin": int(tm.group(1)) if tm else None})
    return steps


def safe_int(val, default):
    try:
        n = int(float(str(val).strip()))
        return n if n > 0 else default
    except Exception:
        return default


def fetch_indian_dataset():
    csv_text = None
    for url in INDIAN_CSV_MIRRORS:
        try:
            csv_text = fetch_text(url)
            if csv_text and "TranslatedRecipeName" in csv_text[:1000]:
                print(f"Loaded Indian dataset from: {url}")
                break
        except Exception:
            continue

    if not csv_text:
        print("Warning: Could not reach Indian dataset mirrors.")
        return []

    recipes = []
    reader = csv.DictReader(io.StringIO(csv_text))
    for idx, row in enumerate(reader):
        title = (row.get("TranslatedRecipeName") or row.get("RecipeName") or "").strip()
        # Clean "- Indian Recipe" suffixes if present
        title = re.sub(r"\s*[-|]\s*.*recipe.*$", "", title, flags=re.I).strip()
        if not title:
            continue

        raw_ings = (row.get("TranslatedIngredients") or row.get("Ingredients") or "").strip()
        ingredients = []
        for part in raw_ings.split(","):
            p = part.strip()
            if p:
                ingredients.append({"amount": None, "unit": "", "rawMeasure": "", "item": p})

        raw_inst = (row.get("TranslatedInstructions") or row.get("Instructions") or "").strip()
        steps = extract_steps(raw_inst)
        if not ingredients or not steps:
            continue

        diet_str = (row.get("Diet") or "").strip()
        region = (row.get("Cuisine") or "Indian").strip()
        course = (row.get("Course") or "Indian Main").strip()
        is_veg = classify_veg(title, diet_str, ingredients, set())

        img = (row.get("image-url") or row.get("Image-URL") or "").strip()
        if not img:
            pool = INDIAN_FALLBACK_IMAGES["veg" if is_veg else "nonveg"]
            img = pool[idx % len(pool)]

        recipes.append({
            "id": f"ind-{row.get('Srno') or idx}",
            "title": title,
            "cuisine": "Indian",
            "region": region if region.lower() != "indian" else "India",
            "category": course,
            "isVeg": is_veg,
            "prepMin": safe_int(row.get("PrepTimeInMins"), 15),
            "cookMin": safe_int(row.get("CookTimeInMins"), 25),
            "servings": safe_int(row.get("Servings"), 4),
            "calories": 380 if is_veg else 510,
            "image": img,
            "youtube": f"https://www.youtube.com/results?search_query={urllib.request.quote(title + ' recipe')}",
            "ingredients": ingredients,
            "steps": steps,
        })

        if MAX_INDIAN_RECIPES and len(recipes) >= MAX_INDIAN_RECIPES:
            break

    print(f"Fetched {len(recipes)} Indian recipes from CSV dataset.")
    return recipes


def fetch_themealdb():
    recipes = []
    veg_ids = set()
    for cat in ("Vegetarian", "Vegan"):
        try:
            data = fetch_json(f"https://www.themealdb.com/api/json/v1/1/filter.php?c={cat}")
            for m in data.get("meals") or []:
                veg_ids.add(str(m["idMeal"]))
        except Exception:
            pass

    for ch in string.ascii_lowercase:
        try:
            data = fetch_json(f"https://www.themealdb.com/api/json/v1/1/search.php?f={ch}")
        except Exception:
            continue
        for meal in data.get("meals") or []:
            ingredients = []
            for i in range(1, 21):
                item = (meal.get(f"strIngredient{i}") or "").strip()
                measure = (meal.get(f"strMeasure{i}") or "").strip()
                if item:
                    parsed = parse_measure(measure)
                    parsed["item"] = item
                    ingredients.append(parsed)

            meal_id = str(meal.get("idMeal", ""))
            title = (meal.get("strMeal") or "").strip()
            cuisine = (meal.get("strArea") or "Global").strip()
            category = (meal.get("strCategory") or "Main").strip()
            is_veg = classify_veg(title, category, ingredients, veg_ids, meal_id)

            recipes.append({
                "id": f"mealdb-{meal_id}",
                "title": title,
                "cuisine": cuisine,
                "region": cuisine,
                "category": category,
                "isVeg": is_veg,
                "prepMin": 15,
                "cookMin": 25,
                "servings": 4,
                "calories": 390 if is_veg else 520,
                "image": meal.get("strMealThumb") or "",
                "youtube": meal.get("strYoutube") or "",
                "ingredients": ingredients,
                "steps": extract_steps(meal.get("strInstructions") or ""),
            })
        time.sleep(0.2)
    return recipes


def fetch_dummyjson():
    recipes = []
    try:
        data = fetch_json("https://dummyjson.com/recipes?limit=0")
    except Exception:
        return recipes

    for r in data.get("recipes") or []:
        ingredients =
