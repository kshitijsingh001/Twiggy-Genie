

import json

# Step 1: Load restaurants data
with open("dataset/restaurants.json", "r", encoding="utf-8") as file:
    restaurants = json.load(file)

# Step 2: Load dishes data
with open("dataset/dishes.json", "r", encoding="utf-8") as file:
    dishes = json.load(file)

# Step 3: Load intents data
with open("dataset/intents.json", "r", encoding="utf-8") as file:
    intents = json.load(file)

# Step 4: Print total records
print("Total Restaurants:", len(restaurants))
print("Total Dishes:", len(dishes))
print("Total Intents:", len(intents))

# Step 5: Collect all restaurant IDs
restaurant_ids = set()

for restaurant in restaurants:
    restaurant_ids.add(restaurant["id"])

# Step 6: Check dish-restaurant relationship
invalid_dishes = []

for dish in dishes:
    if dish["restaurant_id"] not in restaurant_ids:
        invalid_dishes.append(dish["id"])

print("Invalid Dish References:", len(invalid_dishes))
print("Invalid Dish IDs:", invalid_dishes)
