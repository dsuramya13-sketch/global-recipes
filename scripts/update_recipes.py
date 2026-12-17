
import json
import re
import string
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_FILE = ROOT / "recipes.json"

HEADERS = {"User-Agent": "GlobalRecipeHubUpdater/1.0"}

NON_VEG_CATEGORIES = {"beef", "chicken", "lamb", "pork", "seafood", "goat"}
VEG_CATEGORIES = {"vegetarian", "vegan", "dessert"}
NON_VEG_KEYWORDS = [
    "chicken", "beef", "pork", "lamb", "mutton", "goat", "fish", "salmon", "tuna",
    "prawn", "prawns", "shrimp", "crab", "lobster", "bacon", "ham", "sausage",
    "turkey", "duck", "veal", "venison", "anchovy", "anchovies", "sardine",
    "mackerel", "cod", "haddock", "tilapia", "clam", "mussel", "oyster", "squid",
    "calamari", "octopus", "chorizo", "pepperoni", "salami", "prosciutto", "steak",
    "brisket", "meatball", "mince", "keema", "egg", "eggs", "omelette", "frittata",
    "oyster sauce", "fish sauce", "worcestershire", "gelatin", "bone broth",
    "chicken stock", "beef stock", "chicken broth", "beef broth",
]


def fetch_json(url: str):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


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
    if cat in NON_VEG_CATEGORIES:
        return False
    if has_non_veg_keyword(title):
        return False
    ing_blob = " ".join(i.get("item", "") for i in ingredients)
    if has_non_veg_keyword(ing_blob):
        return False
    if cat in VEG_CATEGORIES:
        return True
    return True


def parse_measure(raw: str):
    clean = (raw or "").strip()
    m = re.match(r"^(\d+(?:\.\d+)?|\d+/\d+)\s*(g|kg|ml|l|oz|lb|cup|cups|tbsp|tsp|pcs)?(.*)$", clean, re.I)
    if m:
        num_str, unit, rest = m.group(1), (m.group(2) or "").lower(), (m.group(3) or "").strip()
        try:
            if "/" in num_str:
                a, b = num_str.split("/", 1)
                amt = float(a) / float(b)
            else:
                amt = float(num_str)
            return {"amount": round(amt, 2), "unit": unit or rest, "rawMeasure": clean}
        except ValueError:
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
        time.sleep(0.2)  # polite rate limit
    return recipes


def fetch_dummyjson():
    recipes = []
    try:
        data = fetch_json("https://dummyjson.com/recipes?limit=0")
    except Exception:
        return recipes

    for r in data.get("recipes") or []:
        ingredients = []
        for raw_ing in r.get("ingredients") or []:
            ingredients.append({"amount": None, "unit": "", "rawMeasure": "", "item": str(raw_ing).strip()})

        steps = []
        for s in r.get("instructions") or []:
            tm = re.search(r"\b(\d{1,2})\s*(?:min|mins|minute|minutes)\b", s, re.I)
            steps.append({"text": str(s).strip(), "timerMin": int(tm.group(1)) if tm else None})

        title = (r.get("name") or "").strip()
        cuisine = (r.get("cuisine") or "Global").strip()
        tags = " ".join(r.get("tags") or [])
        is_veg = classify_veg(title, tags, ingredients, set())

        recipes.append({
            "id": f"dummy-{r.get('id')}",
            "title": title,
            "cuisine": cuisine,
            "region": cuisine,
            "category": (r.get("mealType") or ["Main"])[0],
            "isVeg": is_veg,
            "prepMin": r.get("prepTimeMinutes") or 15,
            "cookMin": r.get("cookTimeMinutes") or 25,
            "servings": r.get("servings") or 4,
            "calories": r.get("caloriesPerServing") or (380 if is_veg else 510),
            "image": r.get("image") or "",
            "youtube": f"https://www.youtube.com/results?search_query={urllib.request.quote(title + ' recipe')}",
            "ingredients": ingredients,
            "steps": steps,
        })
    return recipes


def norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (title or "").lower())


def main():
    existing = []
    if OUTPUT_FILE.exists():
        try:
            existing = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
        except Exception:
            existing = []

    fetched = fetch_themealdb() + fetch_dummyjson()

    merged_by_title = {}
    for rec in existing:
        key = norm_title(rec.get("title", ""))
        if key:
            merged_by_title[key] = rec

    for rec in fetched:
        key = norm_title(rec.get("title", ""))
        if key:
            merged_by_title[key] = rec

    final_list = sorted(merged_by_title.values(), key=lambda r: (r.get("cuisine", ""), r.get("title", "")))
    OUTPUT_FILE.write_text(json.dumps(final_list, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved {len(final_list)} total recipes to {OUTPUT_FILE.name}")


if __name__ == "__main__":
    main()
