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
