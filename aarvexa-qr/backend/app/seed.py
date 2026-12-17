import os
from .database import SessionLocal
from . import models
from .security import hash_password, new_qr_token

MENU = [
    ("Starters", [
        ("Paneer Tikka", "Smoky char-grilled cottage cheese, mint chutney", 249, True, "https://images.unsplash.com/photo-1567188040759-fb8a883dc6d8?w=800", "Less spicy, Extra spicy, No onion"),
        ("Crispy Corn", "Golden corn kernels tossed with chilli and herbs", 199, True, "https://images.unsplash.com/photo-1551754655-cd27e38d2076?w=800", "Less spicy, Extra spicy"),
        ("Chicken 65", "Fiery South-Indian fried chicken with curry leaves", 299, False, "https://images.unsplash.com/photo-1610057099443-fde8c4d50f91?w=800", "Less spicy, Extra spicy, Boneless"),
    ]),
    ("Main Course", [
        ("Butter Chicken", "Creamy tomato makhani, tandoori chicken, kasuri methi", 349, False, "https://images.unsplash.com/photo-1603894584373-5ac82b2ae398?w=800", "Less spicy, Extra spicy, Less cream"),
        ("Dal Tadka + Jeera Rice", "Yellow dal tempered in ghee with cumin rice", 249, True, "https://images.unsplash.com/photo-1546833999-b9f581a1996d?w=800", "Less spicy, No garlic"),
        ("Veg Biryani", "Layered basmati, seasonal vegetables, raita", 279, True, "https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?w=800", "Less spicy, Extra spicy, No raita"),
        ("Chicken Biryani", "Hyderabadi dum biryani with mirchi ka salan", 329, False, "https://images.unsplash.com/photo-1606491956689-2ea866880c84?w=800", "Less spicy, Extra spicy"),
    ]),
    ("Breads & Sides", [
        ("Butter Naan", "Tandoor-baked, brushed with butter", 60, True, "https://images.unsplash.com/photo-1565557623262-b51c2513a641?w=800", "No butter, Extra butter"),
        ("Garlic Naan", "Garlic and coriander naan", 80, True, "https://images.unsplash.com/photo-1565557623262-b51c2513a641?w=800", "No butter"),
    ]),
    ("Desserts & Drinks", [
        ("Gulab Jamun (2 pc)", "Warm khoya dumplings in rose syrup", 120, True, "https://images.unsplash.com/photo-1666190092159-3171cf0fbb12?w=800", ""),
        ("Cold Coffee", "Blended cold coffee with vanilla ice cream", 160, True, "https://images.unsplash.com/photo-1461023058943-07fcbe16d735?w=800", "Less sugar, No ice cream"),
        ("Fresh Lime Soda", "Sweet, salted or mixed", 90, True, "https://images.unsplash.com/photo-1556679343-c7306c1976bc?w=800", "Sweet, Salted, Mixed"),
    ]),
]

def seed_if_empty():
    db = SessionLocal()
    try:
        if db.query(models.Restaurant).first():
            return
        r = models.Restaurant(name=os.getenv("SEED_RESTAURANT_NAME", "Spice Route Kitchen"),
                              slug="spice-route", description="North Indian & Mughlai kitchen — scan, order, relax.",
                              address="12 MG Road, Bengaluru", phone="+91 98765 43210", tax_rate=5.0)
        db.add(r); db.flush()
        users = [
            ("Restaurant Owner", os.getenv("SEED_ADMIN_EMAIL", "admin@aarvexa.in"),
             os.getenv("SEED_ADMIN_PASSWORD", "Admin@12345"), "admin"),
            ("Reception Desk", "reception@aarvexa.in", "Reception@123", "reception"),
            ("Kitchen Team", "kitchen@aarvexa.in", "Kitchen@123", "kitchen"),
        ]
        for name, email, pw, role in users:
            db.add(models.User(restaurant_id=r.id, name=name, email=email,
                               password_hash=hash_password(pw), role=role))
        for i in range(1, 9):
            db.add(models.RestaurantTable(restaurant_id=r.id, label=f"T{i}", qr_token=new_qr_token()))
        for idx, (cat_name, items) in enumerate(MENU):
            c = models.Category(restaurant_id=r.id, name=cat_name, sort_order=idx)
            db.add(c); db.flush()
            for name, desc, price, veg, img, cust in items:
                db.add(models.MenuItem(restaurant_id=r.id, category_id=c.id, name=name, description=desc,
                                       price=price, is_veg=veg, image_url=img, customizations=cust))
        db.commit()
    finally:
        db.close()
