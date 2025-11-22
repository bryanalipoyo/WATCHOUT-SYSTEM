from flask import Flask, render_template, request, redirect, url_for, flash, session
import sqlite3
import os
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from datetime import datetime


app = Flask(__name__)
app.secret_key = 'your_fixed_secret_key'

DB_FILE = "watchout.db"
UPLOAD_FOLDER = 'static/images'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
os.makedirs(UPLOAD_FOLDER, exist_ok=True)


def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()


    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fullname TEXT NOT NULL,
        email TEXT NOT NULL,
        username TEXT NOT NULL UNIQUE,
        password TEXT NOT NULL,
        role TEXT DEFAULT 'user'
    )''')


    c.execute('''CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        price REAL NOT NULL,
        image TEXT NOT NULL,
        category TEXT NOT NULL,
        stock INTEGER DEFAULT 0
    )''')


    c.execute('''CREATE TABLE IF NOT EXISTS cart (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        product_id INTEGER,
        quantity INTEGER DEFAULT 1
    )''')


    c.execute('''CREATE TABLE IF NOT EXISTS feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER,
        name TEXT NOT NULL,
        rating INTEGER NOT NULL,
        message TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')


    c.execute('''CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        fullname TEXT,
        email TEXT,
        address TEXT,
        city TEXT,
        zipcode TEXT,
        payment_method TEXT,
        total REAL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')


    c.execute('''CREATE TABLE IF NOT EXISTS order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER,
        product_id INTEGER,
        product_name TEXT,
        quantity INTEGER,
        price REAL
    )''')


    c.execute("SELECT * FROM users WHERE username=?", ('admin',))
    if not c.fetchone():
        c.execute(
            "INSERT INTO users (fullname, email, username, password, role) VALUES (?, ?, ?, ?, ?)",
            ('Administrator', 'admin@watchout.com', 'admin', generate_password_hash('admin123'), 'admin')
        )
        print("Default admin created (username: admin / password: admin123)")

    conn.commit()
    conn.close()



def get_db_connection():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def current_user():
    return session.get('user_id')

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get('role') != 'admin':
            flash("Access denied.", "danger")
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS




@app.route('/')
def home():
    return render_template('index.html')

@app.route('/about')
def about():
    return render_template('about.html')

@app.route('/contact')
def contact():
    return render_template('contact.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        fullname = request.form['fullname']
        email = request.form['email']
        username = request.form['username']
        password = request.form['password']
        role = request.form.get('role', 'user')

        hashed_password = generate_password_hash(password)

        conn = get_db_connection()
        try:
            conn.execute(
                "INSERT INTO users (fullname, email, username, password, role) VALUES (?, ?, ?, ?, ?)",
                (fullname, email, username, hashed_password, role)
            )
            conn.commit()
            flash("Registration successful! Please login.", "success")
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash("Username already exists!", "danger")
        finally:
            conn.close()
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        conn = get_db_connection()
        user = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        conn.close()

        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['fullname'] = user['fullname']
            session['username'] = user['username']
            session['role'] = user['role']
            flash("Login successful!", "success")
            return redirect(url_for('admin_dashboard') if user['role'] == 'admin' else url_for('buy'))
        else:
            flash("Invalid username or password.", "danger")
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash("Logged out successfully!", "info")
    return redirect(url_for('login'))


@app.route('/buy')
def buy():
    conn = get_db_connection()
    products = conn.execute("SELECT * FROM products").fetchall()
    conn.close()
    return render_template('buy.html', products=products)


@app.route('/product/<int:product_id>', methods=['GET', 'POST'])
def product(product_id):
    conn = get_db_connection()

    if request.method == 'POST':
        name = request.form.get('name')
        rating = request.form.get('rating')
        message = request.form.get('message')
        if name and rating and message:
            rating = int(rating)
            if rating < 1 or rating > 5:
                flash("Rating must be between 1 and 5", "danger")
            else:
                conn.execute(
                    "INSERT INTO feedback (product_id, name, rating, message) VALUES (?, ?, ?, ?)",
                    (product_id, name, rating, message)
                )
                conn.commit()
                flash("Feedback submitted!", "success")
                return redirect(url_for('product', product_id=product_id))

    product = conn.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
    feedbacks = conn.execute(
        "SELECT * FROM feedback WHERE product_id=? ORDER BY created_at DESC", (product_id,)
    ).fetchall()
    conn.close()

    if not product:
        flash("Product not found!", "danger")
        return redirect(url_for('buy'))

    return render_template('product.html', product=product, feedbacks=feedbacks)


@app.route('/add_to_cart/<int:product_id>', methods=['POST'])
def add_to_cart(product_id):
    user_id = current_user()
    if not user_id:
        flash("Please login to add products to cart.", "warning")
        return redirect(url_for('login'))

    quantity = int(request.form.get('quantity', 1))
    if quantity < 1:
        quantity = 1

    conn = get_db_connection()
    product = conn.execute("SELECT stock FROM products WHERE id=?", (product_id,)).fetchone()
    if not product or product['stock'] <= 0:
        flash("Sorry, this product is out of stock!", "danger")
        conn.close()
        return redirect(url_for('product', product_id=product_id))

    cart_item = conn.execute(
        "SELECT id, quantity FROM cart WHERE user_id=? AND product_id=?",
        (user_id, product_id)
    ).fetchone()

    if cart_item:
        conn.execute("UPDATE cart SET quantity=quantity+? WHERE id=?", (quantity, cart_item['id']))
    else:
        conn.execute("INSERT INTO cart (user_id, product_id, quantity) VALUES (?, ?, ?)", (user_id, product_id, quantity))

    conn.execute("UPDATE products SET stock=stock-? WHERE id=?", (quantity, product_id))
    conn.commit()
    conn.close()
    flash("Item added to cart!", "success")
    return redirect(url_for('cart'))


@app.route('/buy_now/<int:product_id>')
def buy_now(product_id):
    user_id = current_user()
    if not user_id:
        flash("Please login to continue.", "warning")
        return redirect(url_for('login'))

    conn = get_db_connection()
    product = conn.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
    conn.close()

    if not product or product['stock'] <= 0:
        flash("Product out of stock!", "danger")
        return redirect(url_for('buy'))

    session['buy_now'] = {
        'product_id': product['id'],
        'name': product['name'],
        'price': product['price'],
        'image': product['image'],
        'quantity': 1
    }

    return redirect(url_for('payment'))


@app.route('/cart')
def cart():
    user_id = current_user()
    if not user_id:
        flash("Please login to view your cart.", "warning")
        return redirect(url_for('login'))

    conn = get_db_connection()
    cart_items = conn.execute(
        '''
        SELECT cart.id AS cart_id, products.id AS product_id, products.name, products.price, products.image, cart.quantity
        FROM cart
        JOIN products ON cart.product_id = products.id
        WHERE cart.user_id=?
        ''', (user_id,)
    ).fetchall()
    conn.close()

    total = sum(float(item['price']) * int(item['quantity']) for item in cart_items)
    shipping_fee = 250
    total_with_shipping = total + shipping_fee

    return render_template('cart.html', cart_items=cart_items, total_with_shipping=total_with_shipping)


@app.route('/update_cart/<int:cart_id>', methods=['POST'])
def update_cart(cart_id):
    user_id = current_user()
    if not user_id:
        flash("Please login to update cart.", "warning")
        return redirect(url_for('login'))

    quantity = int(request.form.get('quantity', 1))
    if quantity < 1:
        quantity = 1

    conn = get_db_connection()
    conn.execute("UPDATE cart SET quantity=? WHERE id=? AND user_id=?", (quantity, cart_id, user_id))
    conn.commit()
    conn.close()
    flash("Cart updated successfully!", "success")
    return redirect(url_for('cart'))


@app.route('/remove_cart/<int:cart_id>')
def remove_cart(cart_id):
    user_id = current_user()
    if not user_id:
        flash("Please login to update cart.", "warning")
        return redirect(url_for('login'))

    conn = get_db_connection()
    conn.execute("DELETE FROM cart WHERE id=? AND user_id=?", (cart_id, user_id))
    conn.commit()
    conn.close()
    flash("Item removed from cart.", "success")
    return redirect(url_for('cart'))


@app.route('/payment')
def payment():
    user_id = current_user()
    if not user_id:
        flash("Please login to continue to payment.", "warning")
        return redirect(url_for('login'))

    conn = get_db_connection()
    buy_now_item = session.get('buy_now')

    if buy_now_item:
        cart_items = [buy_now_item]
        total = float(buy_now_item['price']) * int(buy_now_item['quantity'])
    else:
        cart_items = conn.execute(
            '''
            SELECT products.id, products.name, products.price, products.image, cart.quantity
            FROM cart
            JOIN products ON cart.product_id = products.id
            WHERE cart.user_id=?
            ''', (user_id,)
        ).fetchall()
        total = sum(float(item['price']) * int(item['quantity']) for item in cart_items)

    shipping_fee = 250
    total_with_shipping = total + shipping_fee
    conn.close()

    if not cart_items:
        flash("Your cart is empty!", "info")
        return redirect(url_for('buy'))

    return render_template('payment.html', cart_items=cart_items, total=total,
                           shipping_fee=shipping_fee, total_with_shipping=total_with_shipping)


@app.route('/process_payment', methods=['POST'])
def process_payment():
    user_id = current_user()
    if not user_id:
        flash("Please login to continue.", "warning")
        return redirect(url_for('login'))

 
    fullname = request.form.get('fullname')
    email = request.form.get('email')
    phone = request.form.get('phone')  
    address = request.form.get('address')
    city = request.form.get('city')
    zipcode = request.form.get('zipcode')
    payment_method = request.form.get('payment_method')

  
    buy_now_item = session.pop('buy_now', None)

    conn = get_db_connection()
    cursor = conn.cursor()

    if buy_now_item:
        cart_items = [buy_now_item]
    else:
        cart_items = cursor.execute(
            "SELECT cart.product_id, products.name, products.price, cart.quantity FROM cart JOIN products ON cart.product_id = products.id WHERE cart.user_id=?",
            (user_id,)
        ).fetchall()

    if not cart_items:
        flash("Your cart is empty!", "info")
        conn.close()
        return redirect(url_for('buy'))


    total = sum(float(item['price']) * int(item['quantity']) for item in cart_items)
    shipping_fee = 250
    service_charge = 50
    total_with_shipping = total + shipping_fee + service_charge


    cursor.execute(
        "INSERT INTO orders (user_id, fullname, email, address, city, zipcode, payment_method, total, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, fullname, email, address, city, zipcode, payment_method, total_with_shipping, datetime.now())
    )
    order_id = cursor.lastrowid


    for item in cart_items:
        cursor.execute(
            "INSERT INTO order_items (order_id, product_id, product_name, quantity, price) VALUES (?, ?, ?, ?, ?)",
            (order_id, item['product_id'], item['name'], item['quantity'], item['price'])
        )


    if not buy_now_item:
        cursor.execute("DELETE FROM cart WHERE user_id=?", (user_id,))

    conn.commit()
    conn.close()

    flash(f"Payment successful via {payment_method}! Your order has been placed.", "success")
    return redirect(url_for('order_success', order_id=order_id))


@app.route('/order_success/<int:order_id>')
def order_success(order_id):
    user_id = current_user()
    if not user_id:
        flash("Please login to view your orders.", "warning")
        return redirect(url_for('login'))

    conn = get_db_connection()
    order = conn.execute("SELECT * FROM orders WHERE id=? AND user_id=?", (order_id, user_id)).fetchone()
    order_items = conn.execute("SELECT * FROM order_items WHERE order_id=?", (order_id,)).fetchall()
    conn.close()

    if not order:
        flash("Order not found!", "danger")
        return redirect(url_for('buy'))

    return render_template('order_success.html', order=order, order_items=order_items)


@app.route('/orders')
def orders():
    user_id = current_user()
    if not user_id:
        flash("Please login to view your orders.", "warning")
        return redirect(url_for('login'))

    conn = get_db_connection()
    orders = conn.execute(
        "SELECT * FROM orders WHERE user_id=? ORDER BY created_at DESC", (user_id,)
    ).fetchall()
    conn.close()
    return render_template('my_orders.html', orders=orders)



@app.route('/admin/dashboard')
@admin_required
def admin_dashboard():
    conn = get_db_connection()
    products = conn.execute("SELECT * FROM products").fetchall()
    conn.close()
    return render_template('admin_dashboard.html', products=products)

@app.route('/admin/add_product', methods=['GET', 'POST'])
@admin_required
def add_product():
    if request.method == 'POST':
        name = request.form['name']
        price = float(request.form['price'])
        category = request.form['category']
        stock = int(request.form.get('stock', 0))
        file = request.files['image']

        if not file or file.filename == '':
            flash("Please select an image.", "warning")
            return redirect(request.url)

        if not allowed_file(file.filename):
            flash("Invalid file type! Allowed types: png, jpg, jpeg, gif", "danger")
            return redirect(request.url)

       
        filename = secure_filename(file.filename)
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))

       
        conn = get_db_connection()
        conn.execute(
            "INSERT INTO products (name, price, image, category, stock) VALUES (?, ?, ?, ?, ?)",
            (name, price, filename, category, stock)
        )
        conn.commit()
        conn.close()

        flash("Product added successfully!", "success")
        return redirect(url_for('admin_dashboard'))

    return render_template('add_product.html')

@app.route('/admin/edit_product/<int:product_id>', methods=['GET', 'POST'])
@admin_required
def edit_product(product_id):
    conn = get_db_connection()
    product = conn.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()

    if not product:
        flash("Product not found!", "danger")
        conn.close()
        return redirect(url_for('admin_dashboard'))

    if request.method == 'POST':
        name = request.form['name']
        price = float(request.form['price'])
        category = request.form['category']
        stock = int(request.form.get('stock', 0))
        file = request.files.get('image')


        filename = product['image']

       
        if file and file.filename != '':
            if not allowed_file(file.filename):
                flash("Invalid file type! Allowed types: png, jpg, jpeg, gif", "danger")
                return redirect(request.url)
            filename = secure_filename(file.filename)
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))

        conn.execute(
            "UPDATE products SET name=?, price=?, category=?, stock=?, image=? WHERE id=?",
            (name, price, category, stock, filename, product_id)
        )
        conn.commit()
        conn.close()
        flash("Product updated successfully!", "success")
        return redirect(url_for('admin_dashboard'))

    conn.close()
    return render_template('edit_product.html', product=product)

@app.route('/admin/delete_product/<int:product_id>')
@admin_required
def delete_product(product_id):
    conn = get_db_connection()
    conn.execute("DELETE FROM products WHERE id=?", (product_id,))
    conn.commit()
    conn.close()
    flash("Product deleted!", "success")
    return redirect(url_for('admin_dashboard'))


if __name__ == '__main__':
    init_db()
    app.run(debug=True)
