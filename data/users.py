import sqlalchemy
from sqlalchemy import orm

from .db_session import SqlAlchemyBase

# Таблица пользователей
class User(SqlAlchemyBase):
    __tablename__ = 'users'
    ya_user_id = sqlalchemy.Column(sqlalchemy.String, primary_key=True)
    is_temp = sqlalchemy.Column(sqlalchemy.Boolean, default=False)
    formula = orm.relation("Formula", back_populates='user')


