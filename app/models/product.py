from ..extensions import db


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    product_code = db.Column(db.Text, nullable=False, unique=True)
    name = db.Column(db.Text, nullable=False)
    description = db.Column(db.Text, nullable=True)
    unit_of_measure = db.Column(db.Text, nullable=False)
    default_unit_price = db.Column(db.Numeric(12, 2), nullable=True)
    currency = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())
    updated_at = db.Column(db.Text, nullable=False, server_default=db.func.current_timestamp())