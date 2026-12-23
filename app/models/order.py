from ..extensions import db


class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.Text, nullable=False, unique=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id"), nullable=False)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    status = db.Column(db.Text, nullable=False, default="DRAFT")
    customer_reference = db.Column(db.Text, nullable=True)
    requested_delivery_date = db.Column(db.Text, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    currency = db.Column(db.Text, nullable=True)
    subtotal = db.Column(db.Numeric(12, 2), nullable=True)
    total_amount = db.Column(db.Numeric(12, 2), nullable=True)
    version = db.Column(db.Integer, nullable=False, default=1)
    submitted_at = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())
    updated_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())

    items = db.relationship("OrderItem", backref="order", lazy=True)