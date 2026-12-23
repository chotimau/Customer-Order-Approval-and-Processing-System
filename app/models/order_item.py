from ..extensions import db


class OrderItem(db.Model):
    __tablename__ = "order_items"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=True)
    product_code_snapshot = db.Column(db.Text, nullable=False)
    product_name_snapshot = db.Column(db.Text, nullable=False)
    description_snapshot = db.Column(db.Text, nullable=True)
    quantity = db.Column(db.Numeric(12, 3), nullable=False)
    unit_of_measure_snapshot = db.Column(db.Text, nullable=False)
    unit_price_snapshot = db.Column(db.Numeric(12, 2), nullable=True)
    line_total = db.Column(db.Numeric(12, 2), nullable=True)
    created_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())