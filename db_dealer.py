from data import db_session
from data.users import User
from data.formulas import Formula


class DBDealer:
    def __init__(self, path):
        db_session.global_init(path)
        self.session = db_session.create_session()

    # найти существующего или добавить
    def find_user(self, ya_user_id) -> bool:
        if self.session.query(User).filter(User.ya_user_id == ya_user_id).first():
            return False
        user = User()
        user.ya_user_id = ya_user_id
        user.is_temp = bool(ya_user_id.startswith("tmp_user_session"))  # проверка на то, что пользователь временный
        self.session.add(user)
        self.session.commit()
        return True

    # для временных ползователей, для постоянных не делает ничего
    def remove_user(self, ya_user_id):
        user = self.session.query(User).filter(User.ya_user_id == ya_user_id).first()
        if not user.is_temp:
            return
        for formula in list(user.formula):
            self.session.delete(formula)
        self.session.delete(user)
        self.session.commit()

    # проверка пользователя на временность
    def is_tmp_user(self, ya_user_id):
        user = self.session.query(User).filter(User.ya_user_id == ya_user_id).first()
        if user.is_temp:
            return True
        return False

    # новая формула с заданными параметрами
    def new_formula(self, ya_user_id, formula_info):
        formula = Formula()
        formula.ya_user_id = ya_user_id
        formula.dumped_tree, formula.latex, formula.math, formula.image, formula.image_id = formula_info
        self.session.add(formula)
        self.session.commit()

    # история в виде списка
    def get_history(self, ya_user_id):
        user = self.session.query(User).filter(User.ya_user_id == ya_user_id).first()
        ans = []
        for formula in user.formula:
            ans.append((formula.dumped_tree, formula.latex, formula.math, formula.image, formula.image_id))
        return ans

    # перезапись истории
    def set_history(self, ya_user_id, history):
        user = self.session.query(User).filter(User.ya_user_id == ya_user_id).first()
        self.clear_history(ya_user_id)
        for formula_info in history:
            self.new_formula(ya_user_id, formula_info)

    # чистка истории
    def clear_history(self, ya_user_id):
        user = self.session.query(User).filter(User.ya_user_id == ya_user_id).first()
        for formula in list(user.formula):
            self.session.delete(formula)
        self.session.commit()
