"""Global food library seeded by migration 0009 (gym_id NULL, read-only to gyms).

Values are per 100 g (or 100 ml), APPROXIMATE, rounded from commonly published composition
tables (e.g. IFCT 2017 for Indian foods, USDA FoodData Central for others) and typical home
recipes for cooked dishes. They are estimates for planning, not lab values (KNOWN_ISSUES KI-24).

Tuple: (name, category, diet tags, serving name, serving grams, kcal, protein, carbs, fat, fiber)
Diet tags: veg (lacto-vegetarian), vegan, egg, non_veg, jain (no onion/garlic/root vegetables).
"""

import uuid

_NS = uuid.UUID("0b8f1a7c-5d2e-4e91-a3c6-7d4e2f1b9c80")


def food_id(name: str) -> uuid.UUID:
    return uuid.uuid5(_NS, name.lower())


V, VG, E, NV, J = "veg", "vegan", "egg", "non_veg", "jain"

GLOBAL_FOODS: list[tuple[str, str, list[str], str, float, float, float, float, float, float]] = [
    # Grains & breads
    (
        "Roti (whole wheat, plain)",
        "grains",
        [V, VG, J],
        "1 roti (40 g)",
        40,
        297,
        9.8,
        54.0,
        3.7,
        9.0,
    ),
    ("Phulka", "grains", [V, VG, J], "1 phulka (30 g)", 30, 280, 9.5, 55.0, 1.5, 8.5),
    ("Paratha (plain)", "grains", [V, J], "1 paratha (60 g)", 60, 326, 7.0, 45.0, 13.0, 6.0),
    (
        "Rice (white, cooked)",
        "grains",
        [V, VG, J],
        "1 katori (150 g)",
        150,
        130,
        2.7,
        28.0,
        0.3,
        0.4,
    ),
    (
        "Brown rice (cooked)",
        "grains",
        [V, VG, J],
        "1 katori (150 g)",
        150,
        112,
        2.6,
        23.5,
        0.9,
        1.8,
    ),
    ("Poha (cooked)", "grains", [V, VG], "1 plate (150 g)", 150, 130, 2.6, 24.0, 2.8, 1.2),
    ("Upma (rava)", "grains", [V], "1 plate (150 g)", 150, 140, 3.5, 20.0, 5.0, 1.5),
    ("Idli", "grains", [V, VG, J], "2 idlis (80 g)", 80, 130, 4.0, 27.0, 0.6, 1.0),
    ("Dosa (plain)", "grains", [V, VG], "1 dosa (90 g)", 90, 168, 3.9, 29.0, 3.7, 1.0),
    ("Oats (dry)", "grains", [V, VG, J], "40 g", 40, 389, 16.9, 66.0, 6.9, 10.6),
    ("Brown bread", "grains", [V], "2 slices (60 g)", 60, 250, 9.0, 43.0, 3.4, 6.0),
    ("Quinoa (cooked)", "grains", [V, VG, J], "1 katori (150 g)", 150, 120, 4.4, 21.3, 1.9, 2.8),
    # Pulses & legumes
    ("Dal (toor, cooked)", "pulses", [V, VG, J], "1 katori (150 g)", 150, 116, 6.8, 18.0, 1.8, 3.0),
    ("Moong dal (cooked)", "pulses", [V, VG, J], "1 katori (150 g)", 150, 105, 7.0, 18.0, 0.4, 4.0),
    (
        "Chana (chickpeas, cooked)",
        "pulses",
        [V, VG, J],
        "1 katori (150 g)",
        150,
        164,
        8.9,
        27.4,
        2.6,
        7.6,
    ),
    (
        "Rajma (kidney beans, cooked)",
        "pulses",
        [V, VG, J],
        "1 katori (150 g)",
        150,
        127,
        8.7,
        22.8,
        0.5,
        6.4,
    ),
    ("Sprouts (moong)", "pulses", [V, VG], "1 katori (100 g)", 100, 30, 3.0, 5.9, 0.2, 1.8),
    ("Besan chilla", "pulses", [V, VG], "1 chilla (70 g)", 70, 190, 9.0, 22.0, 7.0, 4.0),
    # Dairy & eggs
    ("Milk (toned)", "dairy", [V, J], "1 glass (250 ml)", 250, 58, 3.1, 4.7, 3.0, 0.0),
    ("Curd (dahi)", "dairy", [V, J], "1 katori (150 g)", 150, 60, 3.1, 4.7, 3.3, 0.0),
    ("Greek yogurt (plain)", "dairy", [V, J], "1 cup (150 g)", 150, 97, 9.0, 3.9, 5.0, 0.0),
    ("Paneer", "dairy", [V, J], "100 g", 100, 265, 18.3, 1.2, 20.8, 0.0),
    ("Low-fat paneer", "dairy", [V, J], "100 g", 100, 190, 21.0, 3.0, 10.0, 0.0),
    ("Buttermilk (chaas)", "dairy", [V, J], "1 glass (250 ml)", 250, 25, 1.5, 2.0, 1.0, 0.0),
    (
        "Whey protein (generic)",
        "supplements",
        [V, J],
        "1 scoop (30 g)",
        30,
        390,
        78.0,
        8.0,
        6.0,
        0.0,
    ),
    ("Egg (whole, boiled)", "eggs", [E, NV], "1 egg (50 g)", 50, 155, 12.6, 1.1, 10.6, 0.0),
    ("Egg white (boiled)", "eggs", [E, NV], "2 whites (66 g)", 66, 52, 10.9, 0.7, 0.2, 0.0),
    ("Omelette (2 eggs)", "eggs", [E, NV], "1 omelette (120 g)", 120, 154, 10.6, 1.0, 11.7, 0.0),
    # Meat & fish
    ("Chicken breast (cooked)", "meat", [NV], "100 g", 100, 165, 31.0, 0.0, 3.6, 0.0),
    ("Chicken curry", "meat", [NV], "1 katori (150 g)", 150, 160, 14.0, 4.0, 10.0, 1.0),
    ("Fish (rohu, cooked)", "fish", [NV], "100 g", 100, 120, 20.0, 0.0, 4.0, 0.0),
    ("Fish curry", "fish", [NV], "1 katori (150 g)", 150, 140, 13.0, 4.0, 8.0, 0.8),
    ("Mutton curry", "meat", [NV], "1 katori (150 g)", 150, 210, 15.0, 4.0, 15.0, 0.8),
    ("Tuna (canned in water)", "fish", [NV], "100 g", 100, 116, 25.5, 0.0, 0.8, 0.0),
    # Vegetables & dishes
    (
        "Mixed vegetable sabzi",
        "vegetables",
        [V, VG],
        "1 katori (150 g)",
        150,
        90,
        2.5,
        10.0,
        4.5,
        3.5,
    ),
    (
        "Palak (spinach) sabzi",
        "vegetables",
        [V, VG],
        "1 katori (150 g)",
        150,
        75,
        3.0,
        6.0,
        4.5,
        3.0,
    ),
    ("Bhindi (okra) sabzi", "vegetables", [V, VG], "1 katori (150 g)", 150, 95, 2.2, 9.0, 6.0, 3.5),
    ("Palak paneer", "vegetables", [V], "1 katori (150 g)", 150, 160, 7.5, 6.0, 12.0, 2.5),
    ("Green salad", "vegetables", [V, VG], "1 bowl (100 g)", 100, 25, 1.2, 5.0, 0.2, 2.0),
    ("Cucumber", "vegetables", [V, VG, J], "1 cup (100 g)", 100, 15, 0.7, 3.6, 0.1, 0.5),
    ("Tofu (firm)", "vegetables", [V, VG, J], "100 g", 100, 144, 15.8, 2.8, 8.7, 2.3),
    # Fruit
    ("Banana", "fruit", [V, VG, J], "1 medium (120 g)", 120, 89, 1.1, 22.8, 0.3, 2.6),
    ("Apple", "fruit", [V, VG, J], "1 medium (150 g)", 150, 52, 0.3, 13.8, 0.2, 2.4),
    ("Papaya", "fruit", [V, VG, J], "1 cup (140 g)", 140, 43, 0.5, 10.8, 0.3, 1.7),
    ("Orange", "fruit", [V, VG, J], "1 medium (130 g)", 130, 47, 0.9, 11.8, 0.1, 2.4),
    ("Guava", "fruit", [V, VG, J], "1 medium (100 g)", 100, 68, 2.6, 14.3, 1.0, 5.4),
    # Nuts, seeds & fats
    ("Almonds", "nuts", [V, VG, J], "10 almonds (12 g)", 12, 579, 21.2, 21.6, 49.9, 12.5),
    ("Peanuts (roasted)", "nuts", [V, VG], "1 handful (30 g)", 30, 585, 25.8, 21.5, 49.7, 8.5),
    ("Peanut butter", "nuts", [V, VG], "1 tbsp (16 g)", 16, 588, 25.1, 20.0, 50.4, 6.0),
    ("Walnuts", "nuts", [V, VG, J], "5 halves (15 g)", 15, 654, 15.2, 13.7, 65.2, 6.7),
    ("Chia seeds", "nuts", [V, VG, J], "1 tbsp (12 g)", 12, 486, 16.5, 42.1, 30.7, 34.4),
    ("Ghee", "fats", [V, J], "1 tsp (5 g)", 5, 900, 0.0, 0.0, 100.0, 0.0),
    ("Cooking oil", "fats", [V, VG, J], "1 tsp (5 g)", 5, 884, 0.0, 0.0, 100.0, 0.0),
    # Snacks & drinks
    ("Makhana (roasted)", "snacks", [V, VG, J], "1 bowl (25 g)", 25, 350, 9.7, 76.9, 0.1, 14.5),
    ("Roasted chana", "snacks", [V, VG], "1 handful (30 g)", 30, 369, 22.5, 58.0, 5.2, 16.8),
    ("Sambar", "pulses", [V, VG], "1 katori (150 g)", 150, 65, 3.0, 9.0, 2.0, 2.5),
    ("Tea with milk (no sugar)", "drinks", [V, J], "1 cup (150 ml)", 150, 30, 1.2, 3.0, 1.4, 0.0),
    ("Black coffee", "drinks", [V, VG, J], "1 cup (200 ml)", 200, 2, 0.3, 0.0, 0.0, 0.0),
    ("Coconut water", "drinks", [V, VG, J], "1 glass (250 ml)", 250, 19, 0.7, 3.7, 0.2, 1.1),
]
