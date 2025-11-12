import streamlit as st
from pymongo import MongoClient
import bcrypt
import pandas as pd
from bson.objectid import ObjectId

# ---------------------------
# CONFIG / CONNECTION
# ---------------------------
# Expects streamlit secrets to include a mongo uri and db name:
# Example secrets.toml structure shown below in the message.
@st.cache_resource
def get_db():
    # st.secrets structure:
    # st.secrets["mongo"]["uri"]
    # st.secrets["mongo"]["db"]
    uri = st.secrets["mongo"]["uri"]
    dbname = st.secrets["mongo"]["db"]
    client = MongoClient(uri)
    return client[dbname]

db = get_db()
users_col = db["users"]
products_col = db["products"]

# Admin credentials are stored in secrets (protected). Example provided below.
ADMIN_USERNAME = st.secrets["admin"]["username"]
ADMIN_PASSWORD = st.secrets["admin"]["password"]  # stored in secrets (plaintext) - protected by Streamlit

# ---------------------------
# UTILITIES
# ---------------------------
def hash_password(plain_password: str) -> bytes:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt())

def check_password(plain_password: str, hashed: bytes) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed)

def create_user_record(user_id: str, name: str, username: str, password: str) -> dict:
    """Create and insert a new user. Password will be stored hashed."""
    if users_col.find_one({"username": username}):
        return {"success": False, "message": "Username already exists."}
    hashed = hash_password(password)
    users_col.insert_one({
        "user_id": user_id,
        "name": name,
        "username": username,
        "password": hashed  # bytes stored as binary
    })
    return {"success": True, "message": "User created successfully."}

def get_user_by_username(username: str):
    return users_col.find_one({"username": username})

def delete_user_by_id(doc_id: str):
    try:
        result = users_col.delete_one({"_id": ObjectId(doc_id)})
        return result.deleted_count == 1
    except Exception:
        return False

# ---------------------------
# SEED PRODUCTS (if empty)
# ---------------------------
def seed_products_if_empty():
    if products_col.count_documents({}) == 0:
        sample_products = [
            {"name": "Classic Sneakers", "category": "Shoes", "price": 2499, "stock": 20, "description": "Comfortable everyday sneakers."},
            {"name": "Denim Jeans", "category": "Apparel", "price": 1999, "stock": 15, "description": "Slim fit denim jeans."},
            {"name": "Leather Wallet", "category": "Accessories", "price": 799, "stock": 50, "description": "Genuine leather wallet."},
            {"name": "Sports Watch", "category": "Electronics", "price": 3499, "stock": 10, "description": "Water-resistant sports watch."},
            {"name": "Basic T-Shirt", "category": "Apparel", "price": 499, "stock": 100, "description": "Cotton round-neck t-shirt."}
        ]
        products_col.insert_many(sample_products)

seed_products_if_empty()

# ---------------------------
# UI: Helpers
# ---------------------------
def show_login():
    st.title("Shopping Portal — Login")
    st.info("Login as Admin or User")

    login_type = st.radio("Login as", ("user", "admin"))

    username = st.text_input("Username", key="login_username")
    password = st.text_input("Password", type="password", key="login_password")

    if st.button("Log in"):
        if login_type == "admin":
            if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
                st.success("Admin login successful")
                st.session_state["logged_in"] = True
                st.session_state["is_admin"] = True
                st.session_state["username"] = username
                st.experimental_rerun()
            else:
                st.error("Invalid admin credentials")
        else:
            user = get_user_by_username(username)
            if not user:
                st.error("No such user. Ask admin to create your account.")
            else:
                # user["password"] stored as bytes-like (Binary) - ensure correct type
                stored_password = user["password"]
                # If stored_password is a Binary type from pymongo, convert to bytes
                try:
                    if hasattr(stored_password, "decode"):  # bytes
                        pass
                except Exception:
                    pass

                if check_password(password, stored_password):
                    st.success(f"Welcome, {user.get('name','User')}!")
                    st.session_state["logged_in"] = True
                    st.session_state["is_admin"] = False
                    st.session_state["username"] = username
                    st.session_state["user_id"] = user.get("user_id")
                    st.experimental_rerun()
                else:
                    st.error("Invalid username or password")


def show_admin_page():
    st.title("Admin Dashboard")
    st.write("Create users and manage them.")

    with st.expander("Create new user"):
        with st.form("create_user_form", clear_on_submit=True):
            user_id = st.text_input("User ID (unique)", value="")
            name = st.text_input("Full Name")
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Create user")
            if submitted:
                if not (user_id and name and username and password):
                    st.error("All fields are required.")
                else:
                    result = create_user_record(user_id, name, username, password)
                    if result["success"]:
                        st.success(result["message"])
                    else:
                        st.error(result["message"])

    st.markdown("---")
    st.subheader("Existing users")
    users = list(users_col.find({}, {"password": 0}))  # do not display password
    if users:
        df = pd.DataFrame(users)
        df.index = range(1, len(df) + 1)
        st.dataframe(df)
        for u in users:
            cols = st.columns([3,1])
            cols[0].write(f"**{u.get('name')}** ({u.get('username')}) — ID: {u.get('user_id')}")
            if cols[1].button("Delete", key=str(u.get("_id"))):
                if delete_user_by_id(str(u.get("_id"))):
                    st.success("Deleted user.")
                    st.experimental_rerun()
                else:
                    st.error("Failed to delete user.")
    else:
        st.info("No users found. Create some above.")

    st.markdown("---")
    if st.button("Log out (admin)"):
        for k in ["logged_in", "is_admin", "username", "user_id"]:
            if k in st.session_state:
                del st.session_state[k]
        st.experimental_rerun()

def show_user_page():
    st.title("Shopping Portal — User Area")
    st.write(f"Hello, **{st.session_state.get('username')}** — search products below.")

    # Input field: search query
    query = st.text_input("Search products (name / category) or enter product name to view details", key="search_query")
    col1, col2 = st.columns([3,1])
    if col2.button("Search") or (query and st.session_state.get("auto_search")):
        # simple search
        q = query.strip()
        if q == "":
            st.warning("Enter a search string.")
        else:
            results = list(products_col.find({
                "$or": [
                    {"name": {"$regex": q, "$options": "i"}},
                    {"category": {"$regex": q, "$options": "i"}},
                    {"description": {"$regex": q, "$options": "i"}}
                ]
            }))
            if results:
                st.success(f"Found {len(results)} result(s)")
                for p in results:
                    st.markdown(f"**{p['name']}** — {p['category']} — ₹{p['price']}")
                    st.write(p.get("description", ""))
                    cols = st.columns([1,1,2])
                    qty = cols[0].number_input("Qty", min_value=1, max_value=p.get("stock",1), value=1, key=str(p["_id"])+"_qty")
                    if cols[1].button("Add to cart", key=str(p["_id"])+"_add"):
                        # For demo, we'll just show message (no persistent cart)
                        st.info(f"Added {qty} × {p['name']} to cart (demo).")
                    cols[2].write(f"Stock: {p.get('stock',0)}")
            else:
                st.info("No products matched your query.")
    # simple "Browse all" button
    if st.button("Browse all products"):
        df = pd.DataFrame(list(products_col.find({}, {"name":1,"category":1,"price":1,"stock":1, "_id":0})))
        st.dataframe(df)

    st.markdown("---")
    if st.button("Log out"):
        for k in ["logged_in", "is_admin", "username", "user_id"]:
            if k in st.session_state:
                del st.session_state[k]
        st.experimental_rerun()

# ---------------------------
# APP ROUTING
# ---------------------------
def main():
    # initialize session state
    if "logged_in" not in st.session_state:
        st.session_state["logged_in"] = False
    if "is_admin" not in st.session_state:
        st.session_state["is_admin"] = False

    if not st.session_state["logged_in"]:
        show_login()
    else:
        if st.session_state["is_admin"]:
            show_admin_page()
        else:
            show_user_page()

if __name__ == "__main__":
    main()
