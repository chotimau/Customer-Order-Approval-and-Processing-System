from ..extensions import db


class OrderItem(db.Model):
    __tablename__ = "order_items"
    __table_args__ = (
        db.CheckConstraint("quantity > 0", name="ck_order_items_quantity_positive"),
        db.CheckConstraint(
            "unit_price_snapshot IS NULL OR unit_price_snapshot >= 0",
            name="ck_order_items_unit_price_non_negative",
        ),
        db.CheckConstraint(
            "line_total IS NULL OR line_total >= 0",
            name="ck_order_items_line_total_non_negative",
        ),
    )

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

    order = db.relationship("Order", back_populates="items")
    product = db.relationship("Product", lazy=True)
