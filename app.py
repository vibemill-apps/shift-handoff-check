import os
from datetime import datetime
from fpdf import FPDF
from flask import Flask, render_template, request, redirect, url_for, flash, abort, send_file
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key')
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL', 'sqlite:///handoff_market.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = 'static/uploads'
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# ---------- Models ----------
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    credits = db.Column(db.Integer, default=100)
    items = db.relationship('Item', backref='seller', lazy=True)
    interests = db.relationship('Interest', backref='user', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)
    items = db.relationship('Item', backref='category', lazy=True)

class Item(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    price = db.Column(db.Integer, nullable=False)  # in credits
    photo = db.Column(db.String(200), nullable=True)  # filename in static/uploads
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    sold = db.Column(db.Boolean, default=False)
    seller_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False)
    interests = db.relationship('Interest', backref='item', lazy=True, cascade='all, delete-orphan')

class Interest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey('item.id'), nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('user_id', 'item_id'),)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# ---------- Seed Data ----------
def seed_data():
    if Category.query.first() is not None:
        return
    # Categories
    cat_names = ['Shift Handoff', 'Intraoperative', 'ED to Floor', 'ICU Transfer', 'Pediatric']
    categories = [Category(name=n) for n in cat_names]
    db.session.add_all(categories)
    db.session.flush()  # get ids

    # Demo users
    users_data = [
        ('nurse_sarah', 'sarah@hospital.org', 'password1'),
        ('dr_lee', 'lee@hospital.org', 'password2'),
        ('nurse_james', 'james@hospital.org', 'password3'),
    ]
    users = []
    for uname, email, pw in users_data:
        u = User(username=uname, email=email)
        u.set_password(pw)
        db.session.add(u)
        users.append(u)
    db.session.flush()

    # Items (based on source material)
    items_data = [
        {
            'title': 'I-PASS Handoff Checklist',
            'description': 'Evidence-based structured handoff tool for patient transitions. Includes illness severity, patient summary, action list, situational awareness, and synthesis. Used by major teaching hospitals.',
            'price': 25,
            'seller': users[0],
            'category': categories[0],
            'photo': None
        },
        {
            'title': 'Bedside Handoff Checklist (18-step)',
            'description': 'Comprehensive 18-step checklist for bedside nursing handoffs. Covers patient ID, vitals, meds, equipment, and family updates. Based on Cleveland Clinic initiative.',
            'price': 30,
            'seller': users[1],
            'category': categories[0],
            'photo': None
        },
        {
            'title': 'ED Handoff Protocol',
            'description': 'Emergency Department to inpatient handoff checklist. Includes two-patient ID verification, pregnancy status, pending tests, and POC results. Compliant with Joint Commission standards.',
            'price': 20,
            'seller': users[2],
            'category': categories[2],
            'photo': None
        },
        {
            'title': 'Intraoperative Anesthesia Handoff',
            'description': 'Structured checklist for anesthesia provider handoffs during adult non-cardiac surgery. Reduces omission of critical patient info. Takes 2–5 minutes to complete.',
            'price': 35,
            'seller': users[0],
            'category': categories[1],
            'photo': None
        },
        {
            'title': 'ICU Transfer SBAR Template',
            'description': 'Situation-Background-Assessment-Recommendation template adapted for ICU-to-floor transfers. Includes ventilator settings, drips, and code status.',
            'price': 15,
            'seller': users[1],
            'category': categories[3],
            'photo': None
        },
    ]
    for d in items_data:
        item = Item(
            title=d['title'],
            description=d['description'],
            price=d['price'],
            seller=d['seller'],
            category=d['category'],
            photo=d['photo']
        )
        db.session.add(item)
    db.session.commit()

# ---------- Routes ----------
@app.route('/')
def index():
    category_filter = request.args.get('category')
    search = request.args.get('q', '').strip()
    query = Item.query.filter_by(sold=False)
    if category_filter and category_filter.isdigit():
        query = query.filter_by(category_id=int(category_filter))
    if search:
        query = query.filter(Item.title.contains(search) | Item.description.contains(search))
    items = query.order_by(Item.created_at.desc()).all()
    categories = Category.query.all()
    return render_template('index.html', items=items, categories=categories, selected_category=category_filter, search=search)

@app.route('/items/<int:item_id>')
def item_detail(item_id):
    item = Item.query.get_or_404(item_id)
    return render_template('item_detail.html', item=item)

@app.route('/items/<int:item_id>/pdf')
def item_pdf(item_id):
    item = Item.query.get_or_404(item_id)
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font('Arial', 'B', 16)
    pdf.cell(0, 10, f'Handoff Checklist: {item.title}', ln=True, align='C')
    pdf.ln(10)
    pdf.set_font('Arial', '', 12)
    pdf.cell(0, 10, f'Category: {item.category.name}', ln=True)
    pdf.cell(0, 10, f'Seller: {item.seller.username}', ln=True)
    pdf.cell(0, 10, f'Price: {item.price} credits', ln=True)
    pdf.cell(0, 10, f'Posted: {item.created_at.strftime("%Y-%m-%d %H:%M")}', ln=True)
    pdf.ln(10)
    pdf.set_font('Arial', 'B', 14)
    pdf.cell(0, 10, 'Description:', ln=True)
    pdf.set_font('Arial', '', 12)
    pdf.multi_cell(0, 8, item.description)
    pdf.ln(10)
    if item.photo:
        pdf.image(os.path.join(app.config['UPLOAD_FOLDER'], item.photo), w=100)
    pdf.output('temp_handoff.pdf')
    return send_file('temp_handoff.pdf', as_attachment=True, download_name=f'handoff_{item.id}.pdf')

@app.route('/post', methods=['GET', 'POST'])
@login_required
def post_item():
    categories = Category.query.all()
    if request.method == 'POST':
        title = request.form['title'].strip()
        description = request.form['description'].strip()
        price = request.form.get('price', type=int)
        category_id = request.form.get('category_id', type=int)
        if not title or not description or not price or not category_id:
            flash('All fields required.')
            return render_template('post.html', categories=categories)
        photo = None
        if 'photo' in request.files:
            file = request.files['photo']
            if file.filename:
                allowed = {'png', 'jpg', 'jpeg', 'gif'}
                if '.' in file.filename and file.filename.rsplit('.', 1)[1].lower() in allowed:
                    import uuid
                    ext = file.filename.rsplit('.', 1)[1].lower()
                    filename = f'{uuid.uuid4().hex}.{ext}'
                    file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                    photo = filename
                else:
                    flash('Invalid file type. Allowed: png, jpg, jpeg, gif')
                    return render_template('post.html', categories=categories)
        item = Item(
            title=title,
            description=description,
            price=price,
            category_id=category_id,
            seller=current_user,
            photo=photo
        )
        db.session.add(item)
        db.session.commit()
        flash('Item posted!')
        return redirect(url_for('index'))
    return render_template('post.html', categories=categories)

@app.route('/interest/<int:item_id>', methods=['POST'])
@login_required
def express_interest(item_id):
    item = Item.query.get_or_404(item_id)
    if item.seller_id == current_user.id:
        flash('You cannot express interest in your own item.')
        return redirect(url_for('item_detail', item_id=item_id))
    existing = Interest.query.filter_by(user_id=current_user.id, item_id=item_id).first()
    if existing:
        flash('You already expressed interest.')
    else:
        interest = Interest(user_id=current_user.id, item_id=item_id)
        db.session.add(interest)
        db.session.commit()
        flash('Interest recorded!')
    return redirect(url_for('item_detail', item_id=item_id))

@app.route('/mark_sold/<int:item_id>', methods=['POST'])
@login_required
def mark_sold(item_id):
    item = Item.query.get_or_404(item_id)
    if item.seller_id != current_user.id:
        abort(403)
    item.sold = True
    db.session.commit()
    flash('Item marked as sold.')
    return redirect(url_for('item_detail', item_id=item_id))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user)
            flash('Logged in.')
            return redirect(url_for('index'))
        flash('Invalid username or password.')
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        confirm = request.form['confirm']
        if password != confirm:
            flash('Passwords do not match.')
            return render_template('register.html')
        if User.query.filter_by(username=username).first():
            flash('Username taken.')
            return render_template('register.html')
        if User.query.filter_by(email=email).first():
            flash('Email already registered.')
            return render_template('register.html')
        user = User(username=username, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        login_user(user)
        flash('Account created!')
        return redirect(url_for('index'))
    return render_template('register.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Logged out.')
    return redirect(url_for('index'))

# ---------- Initialize ----------
with app.app_context():
    db.create_all()
    seed_data()

if __name__ == '__main__':
    app.run(debug=True)
