-- AARVEXA QR database schema (generated from SQLAlchemy models)
-- Tables are auto-created on first startup; for production schema changes use Alembic migrations.


CREATE TABLE audit_logs (
	id INTEGER NOT NULL, 
	restaurant_id INTEGER, 
	actor VARCHAR(200), 
	action VARCHAR(120) NOT NULL, 
	detail TEXT, 
	created_at DATETIME, 
	PRIMARY KEY (id)
)

;


CREATE TABLE restaurants (
	id INTEGER NOT NULL, 
	name VARCHAR(160) NOT NULL, 
	slug VARCHAR(80) NOT NULL, 
	logo_url VARCHAR(500), 
	description TEXT, 
	address VARCHAR(300), 
	phone VARCHAR(40), 
	currency VARCHAR(8), 
	tax_rate FLOAT, 
	is_active BOOLEAN, 
	created_at DATETIME, 
	PRIMARY KEY (id)
)

;


CREATE TABLE menu_categories (
	id INTEGER NOT NULL, 
	restaurant_id INTEGER NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	sort_order INTEGER, 
	is_active BOOLEAN, 
	PRIMARY KEY (id), 
	FOREIGN KEY(restaurant_id) REFERENCES restaurants (id)
)

;


CREATE TABLE restaurant_tables (
	id INTEGER NOT NULL, 
	restaurant_id INTEGER NOT NULL, 
	label VARCHAR(40) NOT NULL, 
	qr_token VARCHAR(80) NOT NULL, 
	is_active BOOLEAN, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (restaurant_id, label), 
	FOREIGN KEY(restaurant_id) REFERENCES restaurants (id)
)

;


CREATE TABLE users (
	id INTEGER NOT NULL, 
	restaurant_id INTEGER NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	email VARCHAR(200) NOT NULL, 
	password_hash VARCHAR(500) NOT NULL, 
	role VARCHAR(30) NOT NULL, 
	is_active BOOLEAN, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(restaurant_id) REFERENCES restaurants (id)
)

;


CREATE TABLE menu_items (
	id INTEGER NOT NULL, 
	restaurant_id INTEGER NOT NULL, 
	category_id INTEGER NOT NULL, 
	name VARCHAR(160) NOT NULL, 
	description TEXT, 
	price FLOAT NOT NULL, 
	image_url VARCHAR(600), 
	is_veg BOOLEAN, 
	is_available BOOLEAN, 
	customizations TEXT, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(restaurant_id) REFERENCES restaurants (id), 
	FOREIGN KEY(category_id) REFERENCES menu_categories (id)
)

;


CREATE TABLE orders (
	id INTEGER NOT NULL, 
	restaurant_id INTEGER NOT NULL, 
	table_id INTEGER NOT NULL, 
	order_number VARCHAR(40) NOT NULL, 
	client_order_id VARCHAR(80) NOT NULL, 
	customer_name VARCHAR(120), 
	status VARCHAR(30), 
	special_instructions TEXT, 
	subtotal FLOAT, 
	tax_amount FLOAT, 
	total FLOAT, 
	cancel_reason TEXT, 
	source VARCHAR(30), 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(restaurant_id) REFERENCES restaurants (id), 
	FOREIGN KEY(table_id) REFERENCES restaurant_tables (id)
)

;


CREATE TABLE sessions (
	id INTEGER NOT NULL, 
	jti VARCHAR(80) NOT NULL, 
	user_id INTEGER NOT NULL, 
	expires_at DATETIME NOT NULL, 
	revoked BOOLEAN, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
)

;


CREATE TABLE order_items (
	id INTEGER NOT NULL, 
	order_id INTEGER NOT NULL, 
	menu_item_id INTEGER, 
	name_snapshot VARCHAR(160) NOT NULL, 
	price_snapshot FLOAT NOT NULL, 
	quantity INTEGER NOT NULL, 
	customization VARCHAR(300), 
	notes TEXT, 
	kitchen_status VARCHAR(30), 
	forwarded_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(order_id) REFERENCES orders (id), 
	FOREIGN KEY(menu_item_id) REFERENCES menu_items (id)
)

;


CREATE TABLE order_status_history (
	id INTEGER NOT NULL, 
	order_id INTEGER NOT NULL, 
	old_status VARCHAR(30), 
	new_status VARCHAR(30) NOT NULL, 
	changed_by VARCHAR(200), 
	note TEXT, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(order_id) REFERENCES orders (id)
)

;


CREATE TABLE kitchen_forwards (
	id INTEGER NOT NULL, 
	order_id INTEGER NOT NULL, 
	order_item_id INTEGER NOT NULL, 
	forwarded_by VARCHAR(200), 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(order_id) REFERENCES orders (id), 
	UNIQUE (order_item_id), 
	FOREIGN KEY(order_item_id) REFERENCES order_items (id)
)

;

