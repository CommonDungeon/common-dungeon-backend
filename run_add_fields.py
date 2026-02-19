from dotenv import load_dotenv
import os
import firebase
from source import itemssource

load_dotenv()
firebase.init_firebase(str(os.getenv('FIREBASE_PROJECT')))
itemssource.init_items_source(is_test=False)

# === Edit below ===
# To update ALL items:
# itemssource.add_fields_to_items({"new_field": "default_value"})

# To update specific items by name:
# itemssource.add_fields_to_items({"new_field": "default_value"}, ["Bag of Holding", "Cloak of Protection"])

# To add a new item to the database:
# itemssource.add_item(
#     name="Item Name",
#     description="Item description.",
#     price="1000 gp",
#     rarity=itemssource.init_UNCOMMON,       # common / uncommon / rare / very rare / legendary
#     rarity_level=itemssource.init_TYPE_MAJOR,  # minor / major
#     attunement=False,
#     consumable=False,
#     official=False,
#     banned=False,
#     always_available=False,
#     variants=None                           # optional list of variant names
# )
