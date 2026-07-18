import os
import cloudinary
import cloudinary.uploader
import cloudinary.api
from datetime import datetime
from functools import wraps
from uuid import uuid4

from bson import ObjectId
from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, session, url_for
from flask_pymongo import PyMongo
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

load_dotenv()
cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv("CLOUDINARY_API_SECRET"),
    secure=True
)
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-in-production")
app.config["MONGO_URI"] = os.getenv("MONGO_URI", "mongodb://localhost:27017/campuscraft")
app.config["UPLOAD_FOLDER"] = os.path.join("static", "uploads")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
mongo = PyMongo(app)

CATEGORIES = ["Paintings", "Arabic Calligraphy", "Crochet", "Handmade Keychains",
              "Handmade Jewellery", "Gift Items", "Custom Art", "Other Handmade Products"]
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

def oid(value):
    try: return ObjectId(value)
    except: return None

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def current_user():
    if "user_id" not in session: return None
    return mongo.db.users.find_one({"_id": oid(session["user_id"])})

@app.context_processor
def inject_globals():
    return {"current_user": current_user(), "categories": CATEGORIES}

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def verified_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()

        if not user:
            return redirect(url_for("login"))

        if user.get("verification_status") != "verified" and user.get("role") != "admin":

            status = user.get("verification_status")

            if status == "pending":
                flash("Your college account is still pending verification.", "warning")

            elif status == "rejected":
                flash("Your account has been blocked by the administrator. Please contact the admin.", "danger")

            return redirect(url_for("dashboard"))

        return fn(*args, **kwargs)

    return wrapper

def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user or user.get("role") not in roles:
                flash("You are not authorized to access that page.", "danger")
                return redirect(url_for("index"))
            return fn(*args, **kwargs)
        return wrapper
    return decorator

@app.route("/")
def index():
    featured = list(mongo.db.products.find({"approval_status":"approved","featured":True}).limit(6))
    recent = list(mongo.db.products.find({"approval_status":"approved"}).sort("created_at",-1).limit(8))
    creators = list(mongo.db.users.find({"role":"seller","verification_status":"verified"}).limit(4))
    return render_template("index.html", featured=featured, recent=recent, creators=creators)

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        if mongo.db.users.find_one({"email":email}):
            flash("An account with this email already exists.", "danger")
            return redirect(url_for("register"))
        if request.form["password"] != request.form["confirm_password"]:
            flash("Passwords do not match.", "danger")
            return redirect(url_for("register"))
        mongo.db.users.insert_one({
            "name":request.form["name"].strip(),
            "roll_number":request.form["roll_number"].strip(),
            "college_id":request.form["college_id"].strip(),
            "department":request.form["department"].strip(),
            "year":request.form["year"].strip(),
            "email":email,
            "phone": request.form["phone"].strip(),
            "password":generate_password_hash(request.form["password"]),
            "role":"buyer",
            "verification_status":"verified",
            "bio":"",
            "specialization":"",
            "created_at":datetime.utcnow()
        })
        flash("Registration successful. You can now log in.", "success")
        return redirect(url_for("login"))
    return render_template("register.html")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        user = mongo.db.users.find_one({"email":request.form["email"].strip().lower()})
        if user and check_password_hash(user["password"], request.form["password"]):
            session["user_id"] = str(user["_id"])
            flash(f"Welcome, {user['name']}!", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid email or password.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))

@app.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    products = list(mongo.db.products.find({"seller_id":user["_id"]}).sort("created_at",-1))
    orders = list(mongo.db.orders.find({"$or":[{"buyer_id":user["_id"]},{"seller_id":user["_id"]}]}).sort("created_at",-1))
    notifications = list(mongo.db.notifications.find({"user_id":user["_id"]}).sort("created_at",-1).limit(10))
    return render_template("dashboard.html", products=products, orders=orders, notifications=notifications)
@app.route("/notification/delete/<notification_id>", methods=["POST"])
@login_required
def delete_notification(notification_id):
    user = current_user()

    mongo.db.notifications.delete_one({
        "_id": oid(notification_id),
        "user_id": user["_id"]
    })

    flash("Notification deleted.", "success")
    return redirect(url_for("dashboard"))


@app.route("/notifications/clear", methods=["POST"])
@login_required
def clear_notifications():
    user = current_user()

    mongo.db.notifications.delete_many({
        "user_id": user["_id"]
    })

    flash("All notifications cleared.", "success")
    return redirect(url_for("dashboard"))

@app.route("/products")
def products():
    query = request.args.get("q","").strip()
    category = request.args.get("category","").strip()
    sort = request.args.get("sort","").strip()
    customizable = request.args.get("customizable")
    filters = {"approval_status":"approved"}
    if query:
        filters["$or"] = [
            {"name":{"$regex":query,"$options":"i"}},
            {"description":{"$regex":query,"$options":"i"}},
            {"category":{"$regex":query,"$options":"i"}}
        ]
    if category: filters["category"] = category
    if customizable == "1": filters["customizable"] = True
    cursor = mongo.db.products.find(filters)
    if sort == "low": cursor = cursor.sort("price",1)
    elif sort == "high": cursor = cursor.sort("price",-1)
    else: cursor = cursor.sort("created_at",-1)
    return render_template("products.html", products=list(cursor), q=query)

@app.route("/product/<product_id>")
def product_detail(product_id):
    product = mongo.db.products.find_one({"_id":oid(product_id),"approval_status":"approved"})
    if not product: return "Product not found", 404
    creator = mongo.db.users.find_one({"_id":product["seller_id"]})
    return render_template("product_detail.html", product=product, creator=creator)

@app.route("/sell", methods=["GET","POST"])
@login_required
@verified_required
def sell():
    user = current_user()
    if user["role"] == "buyer":
        mongo.db.users.update_one({"_id":user["_id"]},{"$set":{"role":"seller"}})
    if request.method == "POST":
        image = request.files.get("image")
        filename = "placeholder.jpg"
        if image and image.filename and allowed_file(image.filename):
            result = cloudinary.uploader.upload(image)
            filename = result["secure_url"]
        mongo.db.products.insert_one({
            "seller_id":user["_id"],
            "name":request.form["name"].strip(),
            "category":request.form["category"],
            "price":float(request.form["price"]),
            "quantity":int(request.form["quantity"]),
            "description":request.form["description"].strip(),
            "image":filename,
            "customizable":request.form.get("customizable") == "yes",
            "approval_status":"pending",
            "featured":False,
            "created_at":datetime.utcnow()
        })
        flash("Your creation was submitted for admin approval.", "success")
        return redirect(url_for("dashboard"))
    return render_template("sell.html")
@app.route("/product/edit/<product_id>", methods=["GET", "POST"])
@login_required
@verified_required
def edit_product(product_id):
    user = current_user()

    product = mongo.db.products.find_one({
        "_id": oid(product_id),
        "seller_id": user["_id"]
    })

    if not product:
        return "Product not found or unauthorized", 404

    if request.method == "POST":
        update_data = {
            "name": request.form["name"].strip(),
            "category": request.form["category"],
            "price": float(request.form["price"]),
            "quantity": int(request.form["quantity"]),
            "description": request.form["description"].strip(),
            "customizable": request.form.get("customizable") == "yes"
        }

        image = request.files.get("image")

        if image and image.filename:
            result = cloudinary.uploader.upload(image)
            update_data["image"] = result["secure_url"]
        mongo.db.products.update_one(
            {"_id": product["_id"]},
            {"$set": update_data}
        )

        flash("Product updated successfully.", "success")
        return redirect(url_for("dashboard"))

    return render_template("edit_product.html", product=product)

@app.route("/product/delete/<product_id>", methods=["POST"])
@login_required
@verified_required
def delete_product(product_id):
    user = current_user()

    product = mongo.db.products.find_one({
        "_id": oid(product_id),
        "seller_id": user["_id"]
    })

    if not product:
        return "Product not found or unauthorized", 404

    image_url = product.get("image")

    if image_url and "res.cloudinary.com" in image_url:
        try:
            public_id = image_url.split("/")[-1].split(".")[0]
            cloudinary.uploader.destroy(public_id)
        except Exception as e:
            print("Cloudinary delete error:", e)

    mongo.db.products.delete_one({
        "_id": product["_id"]
    })

    flash("Product deleted successfully.", "success")
    return redirect(url_for("dashboard"))
@app.route("/cart/add/<product_id>", methods=["POST"])
@login_required
@verified_required
def add_to_cart(product_id):
    product = mongo.db.products.find_one({"_id":oid(product_id),"approval_status":"approved"})
    if not product or product["quantity"] <= 0:
        flash("This product is unavailable.", "danger")
        return redirect(url_for("products"))
    cart = session.get("cart", {})
    current = int(cart.get(product_id, 0))
    if current + 1 > product["quantity"]:
        flash("You cannot add more than available stock.", "warning")
    else:
        cart[product_id] = current + 1
        session["cart"] = cart
        flash("Added to cart.", "success")
    return redirect(request.referrer or url_for("products"))

@app.route("/cart", methods=["GET","POST"])
@login_required
def cart():
    cart_data = session.get("cart", {})
    items, total = [], 0
    for pid, qty in cart_data.items():
        product = mongo.db.products.find_one({"_id":oid(pid)})
        if product:
            subtotal = product["price"] * qty
            total += subtotal
            items.append({"product":product,"qty":qty,"subtotal":subtotal})
    return render_template("cart.html", items=items, total=total)

@app.route("/cart/update/<product_id>", methods=["POST"])
@login_required
def update_cart(product_id):
    product = mongo.db.products.find_one({"_id":oid(product_id)})
    qty = max(0, int(request.form.get("quantity",1)))
    cart = session.get("cart", {})
    if qty == 0: cart.pop(product_id, None)
    elif product and qty <= product["quantity"]: cart[product_id] = qty
    else: flash("Requested quantity exceeds available stock.", "warning")
    session["cart"] = cart
    return redirect(url_for("cart"))

@app.route("/checkout", methods=["POST"])
@login_required
@verified_required
def checkout():
    user = current_user()
    cart_data = session.get("cart", {})
    if not cart_data:
        flash("Your cart is empty.", "warning")
        return redirect(url_for("cart"))
    created = 0
    for pid, qty in cart_data.items():
        product = mongo.db.products.find_one({"_id":oid(pid),"approval_status":"approved"})
        if not product or product["quantity"] < qty: continue
        order_id = "CC-" + uuid4().hex[:8].upper()
        mongo.db.orders.insert_one({
            "order_id":order_id,
            "buyer_id":user["_id"],
            "seller_id":product["seller_id"],
            "product_id":product["_id"],
            "product_name":product["name"],
            "quantity":qty,
            "total":product["price"]*qty,
            "payment_method":"Pay on Pickup",
            "status":"Order Placed",
            "pickup_note":"",
            "created_at":datetime.utcnow()
        })
        mongo.db.products.update_one({"_id":product["_id"]},{"$inc":{"quantity":-qty}})
        mongo.db.notifications.insert_one({"user_id":product["seller_id"],"message":f"New order received for {product['name']}.","created_at":datetime.utcnow()})
        created += 1
    session["cart"] = {}

    if created > 0:
        flash(
            "Order placed successfully! You can track your order below.",
            "success"
        )
        return redirect(url_for("dashboard") + "#orders")

    flash(
        "Order could not be placed. Please check product availability.",
        "warning"
    )
    return redirect(url_for("cart"))

@app.route("/order/<order_id>/status", methods=["POST"])
@login_required
@role_required("seller","admin")
def update_order_status(order_id):
    user = current_user()
    order = mongo.db.orders.find_one({"_id":oid(order_id)})
    if not order or (user["role"] != "admin" and order["seller_id"] != user["_id"]):
        flash("Unauthorized order update.", "danger")
        return redirect(url_for("dashboard"))
    status = request.form["status"]
    allowed = ["Confirmed","Ready for Pickup","Completed","Cancelled"]
    if status in allowed:
        mongo.db.orders.update_one({"_id":order["_id"]},{"$set":{"status":status,"pickup_note":request.form.get("pickup_note","").strip()}})
        mongo.db.notifications.insert_one({"user_id":order["buyer_id"],"message":f"Order {order['order_id']} is now {status}.","created_at":datetime.utcnow()})
    return redirect(url_for("dashboard"))

@app.route("/wishlist/toggle/<product_id>", methods=["POST"])
@login_required
@verified_required
def toggle_wishlist(product_id):
    user = current_user()
    existing = mongo.db.wishlists.find_one({"user_id":user["_id"],"product_id":oid(product_id)})
    if existing:
        mongo.db.wishlists.delete_one({"_id":existing["_id"]})
        flash("Removed from wishlist.", "success")
    else:
        mongo.db.wishlists.insert_one({"user_id":user["_id"],"product_id":oid(product_id),"created_at":datetime.utcnow()})
        flash("Saved to wishlist.", "success")
    return redirect(request.referrer or url_for("products"))

@app.route("/wishlist")
@login_required
def wishlist():
    user = current_user()
    rows = list(mongo.db.wishlists.find({"user_id":user["_id"]}))
    products = [mongo.db.products.find_one({"_id":r["product_id"]}) for r in rows]
    return render_template("wishlist.html", products=[p for p in products if p])

@app.route("/custom-requests", methods=["GET","POST"])
@login_required
@verified_required
def custom_requests():
    user = current_user()
    if request.method == "POST":
        mongo.db.custom_requests.insert_one({
            "buyer_id":user["_id"],
            "buyer_name": user["name"],
            "buyer_phone": user["phone"],
            "art_type":request.form["art_type"].strip(),
            "category":request.form["category"],
            "required_text":request.form.get("required_text","").strip(),
            "budget":float(request.form["budget"]),
            "required_date":request.form["required_date"],
            "description":request.form["description"].strip(),
            "status":"Open",
            "accepted_by":None,
            "created_at":datetime.utcnow()
        })
        flash("Custom art request posted.", "success")
        return redirect(url_for("custom_requests"))
    requests = list(mongo.db.custom_requests.find().sort("created_at",-1))
    return render_template("custom_requests.html", requests=requests)

@app.route("/custom-requests/<request_id>/accept", methods=["POST"])
@login_required
@role_required("seller")
def accept_custom_request(request_id):
    user = current_user()
    mongo.db.custom_requests.update_one(
    {
        "_id": oid(request_id),
        "status": "Open"
    },
    {
        "$set": {
            "status": "Accepted",
            "accepted_by": user["name"],
            "accepted_phone": user["phone"],
            "accepted_at": datetime.utcnow()
        }
    }
)
    flash("Custom request accepted.", "success")
    return redirect(url_for("custom_requests"))
@app.route("/custom-requests/<request_id>/delete", methods=["POST"])
@login_required
@verified_required
def delete_custom_request(request_id):
    user = current_user()

    result = mongo.db.custom_requests.delete_one({
        "_id": oid(request_id),
        "buyer_id": user["_id"],
        "status": "Open"
    })

    if result.deleted_count:
        flash("Custom request deleted successfully.", "success")
    else:
        flash("You cannot delete this request.", "danger")

    return redirect(url_for("custom_requests"))
@app.route("/custom-requests/<request_id>/edit", methods=["GET", "POST"])
@login_required
@verified_required
def edit_custom_request(request_id):
    user = current_user()

    custom_request = mongo.db.custom_requests.find_one({
        "_id": oid(request_id),
        "buyer_id": user["_id"],
        "status": "Open"
    })

    if not custom_request:
        flash("You cannot edit this request.", "danger")
        return redirect(url_for("custom_requests"))

    if request.method == "POST":
        mongo.db.custom_requests.update_one(
            {"_id": custom_request["_id"]},
            {
                "$set": {
                    "art_type": request.form["art_type"].strip(),
                    "category": request.form["category"],
                    "required_text": request.form.get("required_text", "").strip(),
                    "budget": float(request.form["budget"]),
                    "required_date": request.form["required_date"],
                    "description": request.form["description"].strip()
                }
            }
        )

        flash("Custom request updated successfully.", "success")
        return redirect(url_for("custom_requests"))

    return render_template(
        "edit_custom_request.html",
        request_data=custom_request,
        categories=CATEGORIES
    )

@app.route("/creator/<user_id>")
@login_required
@verified_required
def creator_profile(user_id):
    creator = mongo.db.users.find_one({"_id":oid(user_id),"role":"seller"})
    if not creator: return "Creator not found", 404
    products = list(mongo.db.products.find({"seller_id":creator["_id"],"approval_status":"approved"}))
    completed = mongo.db.orders.count_documents({"seller_id":creator["_id"],"status":"Completed"})
    return render_template("creator.html", creator=creator, products=products, completed=completed)

@app.route("/admin")
@login_required
@role_required("admin")
def admin():
    stats = {
        "students":mongo.db.users.count_documents({}),
        "verified":mongo.db.users.count_documents({"verification_status":"verified"}),
        "pending_students":mongo.db.users.count_documents({"verification_status":"pending"}),
        "sellers":mongo.db.users.count_documents({"role":"seller"}),
        "products":mongo.db.products.count_documents({}),
        "pending_products":mongo.db.products.count_documents({"approval_status":"pending"}),
        "orders":mongo.db.orders.count_documents({})
    }
    users = list(mongo.db.users.find().sort("created_at",-1))
    products = list(mongo.db.products.find().sort("created_at",-1))
    orders = list(mongo.db.orders.find().sort("created_at",-1))
    return render_template("admin.html", stats=stats, users=users, products=products, orders=orders)

@app.route("/admin/user/<user_id>/<action>", methods=["POST"])
@login_required
@role_required("admin")
def admin_user_action(user_id, action):
    if action in ["verified","rejected"]:
        mongo.db.users.update_one({"_id":oid(user_id)},{"$set":{"verification_status":action}})
        mongo.db.notifications.insert_one({"user_id":oid(user_id),"message":f"Your student account status is now {action}.","created_at":datetime.utcnow()})
    return redirect(url_for("admin"))

@app.route("/admin/product/<product_id>/<action>", methods=["POST"])
@login_required
@role_required("admin")
def admin_product_action(product_id, action):
    product = mongo.db.products.find_one({"_id":oid(product_id)})
    if product and action in ["approved","rejected"]:
        mongo.db.products.update_one({"_id":product["_id"]},{"$set":{"approval_status":action}})
        mongo.db.notifications.insert_one({"user_id":product["seller_id"],"message":f"Your product '{product['name']}' was {action}.","created_at":datetime.utcnow()})
    elif product and action == "feature":
        mongo.db.products.update_one({"_id":product["_id"]},{"$set":{"featured":not product.get("featured",False)}})
    return redirect(url_for("admin"))

@app.cli.command("create-admin")
def create_admin():
    email = input("Admin email: ").strip().lower()
    password = input("Admin password: ").strip()
    mongo.db.users.update_one({"email":email},{"$set":{
        "name":"CampusCraft Admin","email":email,"password":generate_password_hash(password),
        "role":"admin","verification_status":"verified","department":"Administration","year":"-",
        "roll_number":"ADMIN","college_id":"ADMIN","bio":"","specialization":"","created_at":datetime.utcnow()
    }}, upsert=True)
    print("Admin ready.")

if __name__ == "__main__":
    app.run(debug=True)
