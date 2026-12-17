import csv
import hashlib
import io
import json
import re
import string
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECIPES_FILE = ROOT / "recipes.json"
STORIES_FILE = ROOT / "stories.json"

HEADERS = {"User-Agent": "FlavorDropUpdater/4.0"}

INDIAN_CSV_MIRRORS = [
    "https://raw.githubusercontent.com/sunn-e/dumy-dataset/main/IndianFoodDatasetCSV.csv",
    "https://raw.githubusercontent.com/sunn-e/dumy-dataset/master/IndianFoodDatasetCSV.csv",
    "https://raw.githubusercontent.com/RIT-INDIA/Recipe-Suggestion-App-/master/IndianFoodDatasetCSV.csv",
    "https://raw.githubusercontent.com/RIT-INDIA/Recipe-Suggestion-App-/main/IndianFoodDatasetCSV.csv",
]

WORLD_CUISINE_MAP = {
    "italian": "Italian",
    "mexican": "Mexican",
    "chinese": "Chinese",
    "thai": "Thai",
    "japanese": "Japanese",
    "french": "French",
    "greek": "Greek",
    "mediterranean": "Mediterranean",
    "american": "American",
    "spanish": "Spanish",
    "vietnamese": "Vietnamese",
    "malaysian": "Malaysian",
    "turkish": "Turkish",
    "british": "British",
    "moroccan": "Moroccan",
    "continental": "Continental",
    "asian": "Asian",
    "middle eastern": "Middle Eastern",
    "african": "African",
    "korean": "Korean",
}

NON_VEG_CATEGORIES = {"beef", "chicken", "lamb", "pork", "seafood", "goat"}
NON_VEG_KEYWORDS = [
    "chicken", "beef", "pork", "lamb", "mutton", "goat", "fish", "salmon", "tuna",
    "prawn", "prawns", "shrimp", "crab", "lobster", "bacon", "ham", "sausage",
    "turkey", "duck", "veal", "venison", "anchovy", "anchovies", "sardine", "mackerel",
    "cod", "haddock", "tilapia", "clam", "mussel", "oyster", "squid", "calamari", "octopus",
    "chorizo", "pepperoni", "salami", "prosciutto", "steak", "brisket", "meatball",
    "mince", "keema", "kheema", "oyster sauce", "fish sauce", "worcestershire", "gelatin",
    "bone broth", "chicken stock", "beef stock", "chicken broth", "beef broth", "surmai", "pomfret",
]

# Signature heritage stories for iconic dishes
SIGNATURE_STORIES = {
    "butterchicken": {
        "origin": "Born in 1950s Old Delhi at Moti Mahal, where leftover tandoori chicken was simmered in a rich tomato-butter-cream gravy so nothing went to waste.",
        "secret": "Char the marinated chicken first, then finish the strained tomato-cashew sauce with crushed roasted kasuri methi.",
        "pairing": "Best torn apart with blistered garlic naan or steamed jeera rice.",
    },
    "paneertikkamasala": {
        "origin": "A vegetarian icon uniting smoky clay-oven Punjabi tikka techniques with velvety restaurant-style spiced tomato gravy.",
        "secret": "Whisking roasted besan into thick hung curd keeps the spice marinade clinging tightly to every paneer cube.",
        "pairing": "Serve alongside butter kulcha, pickled shallots, and mint chutney.",
    },
    "hyderabadichickendumbiryani": {
        "origin": "Perfected in the royal kitchens of the Nizams of Hyderabad, blending Mughlai slow-cooking with fragrant Deccan spices.",
        "secret": "Parboil aged basmati only 70% before sealing the pot on dum so every grain finishes steaming in the saffron-infused chicken juices.",
        "pairing": "Always served with cooling mirchi ka salan and burhani raita.",
    },
    "masaladosa": {
        "origin": "Hailing from Udupi and coastal Karnataka, the crisp fermented crepe became South India's most celebrated breakfast export.",
        "secret": "A well-seasoned hot iron tawa, a quick splash of water before pouring, and a drizzle of ghee create lacy golden edges.",
        "pairing": "Pair with freshly ground coconut chutney and piping hot lentil sambar.",
    },
    "sabudanakhichdi": {
        "origin": "A beloved Maharashtrian upvas staple designed to provide clean, steady energy during Navratri, Ekadashi, and Mahashivratri fasts.",
        "secret": "Soak pearls with just enough water to cover, drain completely, and coat with crushed roasted peanuts before hitting the pan so it never turns sticky.",
        "pairing": "Top with fresh lime juice and enjoy with cool sweetened dahi.",
    },
    "margheritapizza": {
        "origin": "Crafted in Naples in 1889 to honor Queen Margherita of Savoy, displaying the red, white, and green of the Italian flag.",
        "secret": "High heat (250°C+) and fresh San Marzano tomatoes keep the crust blistered outside and airy within.",
        "pairing": "Finish with cold-pressed olive oil and torn sweet basil straight out of the oven.",
    },
}

CUISINE_STORY_BLURBS = {
    "Indian": "Rooted in India's centuries-old spice craft, where whole aromatics are bloomed in warm ghee or oil to build layered depth.",
    "Italian": "Built on the Italian philosophy of letting a handful of peak-season ingredients shine with unhurried technique.",
    "Mexican": "Inspired by Mexico's vibrant culinary heritage, balancing toasted chilies, bright citrus, and earthy aromas.",
    "Thai": "Celebrated for Thai cuisine's signature four-way harmony of spicy, sour, sweet, and savory in every spoonful.",
    "Chinese": "Driven by high-heat wok mastery and balanced umami sauces that lock in fresh texture and aroma.",
    "Japanese": "Guided by Japanese precision and clean umami flavors that highlight natural ingredients without heaviness.",
    "French": "Shaped by classic French kitchen technique, turning simple pantry staples into rich, comforting dishes.",
    "Greek": "Sun-drenched Mediterranean cooking anchored by olive oil, fragrant herbs, and bright lemon.",
    "Mediterranean": "Fresh, vibrant coastal cooking designed for generous sharing around the table.",
    "American": "Bold comfort food engineered for craveable crunch, sear, and crowd-pleasing flavor.",
}

STORY_ACCENTS = ["#FF5A1F", "#7C3AED", "#0EA5E9", "#10B981", "#E11D48", "#D97706"]


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_json(url: str):
    return json.loads(fetch_text(url))


def norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9\u0900-\u097F]", "", (title or "").lower())


def classify_diet(title: str, category: str, ingredients: list, veg_ids: set, meal_id: str = "") -> str:
    cat = (category or "").lower().strip()
    ing_blob = " ".join(i.get("item", "") for i in ingredients)
    combined = f"{title} {cat} {ing_blob}".lower()

    if cat in NON_VEG_CATEGORIES or re.search(r"non[\s-]*veg", cat):
        return "nonveg"
    for kw in NON_VEG_KEYWORDS:
        if re.search(rf"\b{re.escape(kw)}\b", combined):
            return "nonveg"

    cleaned_for_egg = re.sub(
        r"\b(eggplant|eggplants|eggless|egg[\s-]*free|no[\s-]+eggs?|without[\s-]+eggs?)\b",
        " ",
        combined,
        flags=re.I,
    )
    if re.search(r"\b(egg|eggs|yolk|yolks|egg[\s-]*white|omelette|omelet|frittata|shakshuka|eggetarian|anda|ande)\b", cleaned_for_egg) or "अंड" in combined:
        return "egg"

    return "veg"


def is_fasting(title: str, category: str, region: str) -> bool:
    blob = f"{title} {category} {region}".lower()
    return bool(re.search(r"\b(sabudana|vrat|upvas|upwas|fasting|farali|falahari|kuttu|rajgira|singhara|bhagar|varai|sama rice|samak|makhana)\b", blob))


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
    return {"amount": None, "unit": "", "rawMeasure": clean or ""}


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


def resolve_cuisine(raw_cuisine: str):
    c = (raw_cuisine or "Indian").strip()
    cl = c.lower()
    for key, mapped in WORLD_CUISINE_MAP.items():
        if key in cl:
            return mapped, c
    return "Indian", (c if cl != "indian" else "India")


def build_recipe_story(rec: dict) -> dict:
    key = norm_title(rec.get("title", ""))
    for sig_key, sig_story in SIGNATURE_STORIES.items():
        if sig_key in key:
            return sig_story

    cuisine = rec.get("cuisine", "Global")
    region = rec.get("region", cuisine)
    category = rec.get("category", "Classic")
    total_min = (rec.get("prepMin") or 15) + (rec.get("cookMin") or 25)
    ing_names = [i.get("item", "").split(",")[0].strip() for i in (rec.get("ingredients") or [])[:3] if i.get("item")]
    ing_highlight = ", ".join(ing_names) if ing_names else "fresh kitchen staples"

    origin_base = CUISINE_STORY_BLURBS.get(
        cuisine,
        f"A beloved {cuisine} dish from the {region} table, cherished for its comforting aroma and everyday versatility."
    )
    if region and region.lower() != cuisine.lower() and cuisine == "Indian":
        origin_base = f"A regional favorite from {region}, celebrating India's rich tradition of slow-bloomed spices and home-style cooking."

    secret = f"Key flavor drivers include {ing_highlight}. Take your time on the aroma base — this {category.lower()} comes together in about {total_min} minutes."
    pairing = (
        "Serve warm with cooling curd or chutney for an effortless meal."
        if cuisine == "Indian"
        else f"Best enjoyed fresh off the stove with a crisp side or your favorite {cuisine} accompaniment."
    )
    return {"origin": origin_base, "secret": secret, "pairing": pairing}


def fetch_full_csv_dataset():
    csv_text = None
    for url in INDIAN_CSV_MIRRORS:
        try:
            csv_text = fetch_text(url)
            if csv_text and "TranslatedRecipeName" in csv_text[:1000]:
                print(f"Loaded CSV dataset from: {url}")
                break
        except Exception:
            continue

    if not csv_text:
        print("Warning: Could not reach CSV mirrors.")
        return []

    recipes = []
    reader = csv.DictReader(io.StringIO(csv_text))
    for idx, row in enumerate(reader):
        title = (row.get("TranslatedRecipeName") or row.get("RecipeName") or "").strip()
        title = re.sub(r"\s*[-|]\s*.*recipe.*$", "", title, flags=re.I).strip()
        if not title:
            continue

        raw_ings = (row.get("TranslatedIngredients") or row.get("Ingredients") or "").strip()
        ingredients = [{"amount": None, "unit": "", "rawMeasure": "", "item": p.strip()} for p in raw_ings.split(",") if p.strip()]
        steps = extract_steps((row.get("TranslatedInstructions") or row.get("Instructions") or "").strip())
        if not ingredients or not steps:
            continue

        diet_str = (row.get("Diet") or "").strip()
        cuisine, region = resolve_cuisine(row.get("Cuisine") or "Indian")
        course = (row.get("Course") or "Main").strip()
        diet = classify_diet(title, diet_str, ingredients, set())

        img = (row.get("image-url") or row.get("Image-URL") or "").strip()
        if not img.startswith("http"):
            img = ""

        rec = {
            "id": f"csv-{row.get('Srno') or idx}",
            "title": title,
            "cuisine": cuisine,
            "region": region,
            "category": course,
            "diet": diet,
            "isFasting": is_fasting(title, course, region),
            "prepMin": safe_int(row.get("PrepTimeInMins"), 15),
            "cookMin": safe_int(row.get("CookTimeInMins"), 25),
            "servings": safe_int(row.get("Servings"), 4),
            "calories": 380 if diet == "veg" else 510,
            "views": 4800 if img else 1200,
            "image": img,
            "youtube": f"https://www.youtube.com/results?search_query={urllib.request.quote(title + ' recipe')}",
            "ingredients": ingredients,
            "steps": steps,
        }
        rec["story"] = build_recipe_story(rec)
        recipes.append(rec)

    print(f"Fetched {len(recipes)} recipes from CSV dataset.")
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
            diet = classify_diet(title, category, ingredients, veg_ids, meal_id)

            rec = {
                "id": f"mealdb-{meal_id}",
                "title": title,
                "cuisine": cuisine,
                "region": cuisine,
                "category": category,
                "diet": diet,
                "isFasting": is_fasting(title, category, cuisine),
                "prepMin": 15,
                "cookMin": 25,
                "servings": 4,
                "calories": 390 if diet == "veg" else 520,
                "views": 9500,
                "image": (meal.get("strMealThumb") or "").strip(),
                "youtube": (meal.get("strYoutube") or "").strip(),
                "ingredients": ingredients,
                "steps": extract_steps(meal.get("strInstructions") or ""),
            }
            rec["story"] = build_recipe_story(rec)
            recipes.append(rec)
        time.sleep(0.18)
    print(f"Fetched {len(recipes)} recipes from TheMealDB.")
    return recipes


def fetch_dummyjson():
    recipes = []
    try:
        data = fetch_json("https://dummyjson.com/recipes?limit=0")
    except Exception:
        return recipes

    for r in data.get("recipes") or []:
        ingredients = [{"amount": None, "unit": "", "rawMeasure": "", "item": str(i).strip()} for i in (r.get("ingredients") or [])]
        steps = []
        for s in r.get("instructions") or []:
            tm = re.search(r"\b(\d{1,2})\s*(?:min|mins|minute|minutes)\b", s, re.I)
            steps.append({"text": str(s).strip(), "timerMin": int(tm.group(1)) if tm else None})

        title = (r.get("name") or "").strip()
        cuisine = (r.get("cuisine") or "Global").strip()
        tags = " ".join(r.get("tags") or [])
        diet = classify_diet(title, tags, ingredients, set())

        rec = {
            "id": f"dummy-{r.get('id')}",
            "title": title,
            "cuisine": cuisine,
            "region": cuisine,
            "category": (r.get("mealType") or ["Main"])[0],
            "diet": diet,
            "isFasting": is_fasting(title, tags, cuisine),
            "prepMin": r.get("prepTimeMinutes") or 15,
            "cookMin": r.get("cookTimeMinutes") or 25,
            "servings": r.get("servings") or 4,
            "calories": r.get("caloriesPerServing") or (380 if diet == "veg" else 510),
            "views": 11000,
            "image": (r.get("image") or "").strip(),
            "youtube": f"https://www.youtube.com/results?search_query={urllib.request.quote(title + ' recipe')}",
            "ingredients": ingredients,
            "steps": steps,
        }
        rec["story"] = build_recipe_story(rec)
        recipes.append(rec)
    print(f"Fetched {len(recipes)} recipes from DummyJSON.")
    return recipes


def build_stories_feed(all_recipes: list, newly_added_keys: set) -> list:
    """Build an interactive FlavorDrop Stories feed prioritizing newly added & visual dishes."""
    stories = []
    used_ids = set()

    # 1. Promote newly added recipes as "New Drop" stories first
    new_candidates = [r for r in all_recipes if norm_title(r.get("title", "")) in newly_added_keys and r.get("image")]
    # 2. Fill with diverse top visual dishes across cuisines
    visual_pool = [r for r in all_recipes if r.get("image") and not r.get("isFasting")]
    visual_pool.sort(key=lambda r: (-(r.get("views") or 0), r.get("title", "")))

    picked = []
    cuisine_counts = {}
    for rec in new_candidates[:6] + visual_pool:
        if rec["id"] in used_ids:
            continue
        c = rec.get("cuisine", "Global")
        if cuisine_counts.get(c, 0) >= 3 and len(picked) < 18:
            continue
        picked.append((rec, norm_title(rec.get("title", "")) in newly_added_keys))
        used_ids.add(rec["id"])
        cuisine_counts[c] = cuisine_counts.get(c, 0) + 1
        if len(picked) >= 20:
            break

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for idx, (rec, is_new) in enumerate(picked):
        st = rec.get("story") or build_recipe_story(rec)
        h = int(hashlib.md5(rec["id"].encode("utf-8")).hexdigest()[:6], 16)
        stories.append({
            "id": f"story-{rec['id']}",
            "recipeId": rec["id"],
            "title": rec["title"],
            "shortTitle": rec["title"][:16] + ("…" if len(rec["title"]) > 16 else ""),
            "badge": "NEW DROP" if is_new else rec.get("cuisine", "GLOBAL").upper(),
            "cuisine": rec.get("cuisine", "Global"),
            "diet": rec.get("diet", "veg"),
            "image": rec.get("image", ""),
            "accent": STORY_ACCENTS[h % len(STORY_ACCENTS)],
            "updatedAt": today,
            "slides": [
                {"tag": "THE ORIGIN", "headline": rec["title"], "body": st["origin"]},
                {"tag": "CHEF'S SECRET", "headline": "Why It Tastes So Good", "body": st["secret"]},
                {"tag": "HOW TO SERVE", "headline": "Best Pairing", "body": st["pairing"]},
            ],
        })
    return stories


def main():
    existing = []
    if RECIPES_FILE.exists():
        try:
            existing = json.loads(RECIPES_FILE.read_text(encoding="utf-8"))
        except Exception:
            existing = []

    existing_keys = {norm_title(r.get("title", "")) for r in existing if r.get("title")}
    fetched = fetch_full_csv_dataset() + fetch_themealdb() + fetch_dummyjson()

    merged = {}
    for rec in existing:
        key = norm_title(rec.get("title", ""))
        if key:
            if not rec.get("story"):
                rec["story"] = build_recipe_story(rec)
            merged[key] = rec

    newly_added_keys = set()
    for rec in fetched:
        key = norm_title(rec.get("title", ""))
        if not key:
            continue
        if key not in existing_keys:
            newly_added_keys.add(key)
        merged[key] = rec

    final_recipes = sorted(merged.values(), key=lambda r: (-(r.get("views") or 0), r.get("cuisine", ""), r.get("title", "")))
    RECIPES_FILE.write_text(json.dumps(final_recipes, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")

    stories = build_stories_feed(final_recipes, newly_added_keys)
    STORIES_FILE.write_text(json.dumps(stories, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")

    print(f"Saved {len(final_recipes)} recipes ({len(newly_added_keys)} new) to {RECIPES_FILE.name}")
    print(f"Generated {len(stories)} recipe stories in {STORIES_FILE.name}")


if __name__ == "__main__":
    main()
