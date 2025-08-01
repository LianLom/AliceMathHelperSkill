import sqlalchemy
from sqlalchemy import orm

from .db_session import SqlAlchemyBase

# Таблица формул
class Formula(SqlAlchemyBase):
    __tablename__ = 'formulas'
    id = sqlalchemy.Column(sqlalchemy.Integer, primary_key=True, autoincrement=True)
    ya_user_id = sqlalchemy.Column(sqlalchemy.String, sqlalchemy.ForeignKey("users.ya_user_id"))
    dumped_tree = sqlalchemy.Column(sqlalchemy.LargeBinary, nullable=False)
    latex = sqlalchemy.Column(sqlalchemy.String, nullable=False)
    math = sqlalchemy.Column(sqlalchemy.String, nullable=False)
    image_id = sqlalchemy.Column(sqlalchemy.String, nullable=True)
    image = sqlalchemy.Column(sqlalchemy.LargeBinary, nullable=True)
    user = orm.relation('User')