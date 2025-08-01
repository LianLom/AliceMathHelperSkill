from dataclasses import dataclass
from typing import Union

import lark.exceptions
from lark import Lark, Transformer, v_args, Tree
from lark.lexer import Lexer, Token
import re
import pymorphy2

# для бинарного представления деревьев для записи в БД
# for dumping trees
import dill

dill.settings['recurse'] = True  # без этого не работает: деревья - рекурсивные объекты.

morph = pymorphy2.MorphAnalyzer()

# используется для метода M_NORMAL
def normalize(word):
    return morph.parse(word)[0].normal_form


# методы обработки правил - пока только два: приведение в нормальную форму или форма источника
# rule processing methods
M_NORMAL = ("normal",)
M_SOURCE = ("source",)
M_BOTH = ("normal", "source")


# простой класс, представляет правило токенайзера
# simple class, represent tokenizer rule
@dataclass
class Rule:
    word: str
    methods: tuple = M_NORMAL

    def check(self, word):
        for method in self.methods:
            if method == "normal":
                if normalize(word) != self.word:
                    return False
            elif method == "source":
                if word != self.word:
                    return False
        return True


# информация о токене: значение(если есть), кто создал, "словесный" эквивалент
# работает в качестве второго поля в Token()
# simple class, some token info, second field in Token()
class TokenInfo:
    def __init__(self, token_factory, words, value=None):
        self.token_factory = token_factory
        self.ttype = token_factory.ttype  # для удобства
        self.words = words
        self.value = value

    def __str__(self):
        return self.ttype + ((' ' + str(self.value)) if self.value is not None else '')

    def __repr__(self):
        return str(self)


# Базовый класс "создателей" токенов
class TokenFactory:
    need_words = (1,)  # сколько нужно слов натурального языка для создания токена
    ttype = None  # тип создаваемого токена

    @classmethod
    def produce(cls, words):
        return None


# Упрощённый вариант TokenFactory, можем использовать поле rules для предсталения данных
class WordTokenFactory:
    need_words = (1,)
    ttype = None
    rules = {}

    # in child classes dict like {1:  ( (Rule, Value1), (AnotherRule, Value2) ), 2: ...}
    # where Value can be omitted
    # в дочерних классах словарь вида {1:  ( (Rule, Value1), (AnotherRule, Value2) ), 2: ...}
    # где часть Value может быть опущена за ненадобностью - когда токен не имеет значения

    @classmethod
    def produce(cls, words):
        if len(words) not in cls.rules:
            return None
        for phrase_rule in cls.rules[len(words)]:
            value = phrase_rule[-1] if len(phrase_rule) > len(words) else None
            for rule, word in zip(phrase_rule[:len(words)], words):
                if not rule.check(word):
                    break
            else:
                return Token(cls.ttype, TokenInfo(cls, words, value))
        return None


class AddFactory(WordTokenFactory):
    need_words = (1, 2)
    ttype = "_ADD"
    rules = {1: ((Rule("плюс"),), (Rule("прибавить"),)),
             2: ((Rule("прибавить"), Rule("к")), (Rule("сложить"), Rule("c")))}


class SubFactory(WordTokenFactory):
    need_words = (1,)
    ttype = "_SUB"
    rules = {1: ((Rule("минус"),), (Rule("отнять"),), (Rule("вычесть"),))}


class MulFactory(WordTokenFactory):
    need_words = (1, 2)
    ttype = "_MUL"
    rules = {1: ((Rule("на"),),), 2: ((Rule("умножить"), Rule("на")),)}


class DivFactory(WordTokenFactory):
    need_words = (2,)
    ttype = "_DIV"
    rules = {2: ((Rule("поделить"), Rule("на")), (Rule("разделить"), Rule("на")))}


class SimplePowerFactory(WordTokenFactory):
    need_words = (2,)
    ttype = "SPOWER"
    rules = {2: ((Rule("в"), Rule("квадрате", M_SOURCE), 2), (Rule("в"), Rule("кубе", M_SOURCE), 3))}


class NumericPowerFactory():
    need_words = (3,)
    ttype = "SPOWER"  # для грамматики безразлично: простая степень или числовая

    # Так как нужно получить значение, не используем WordTokenFactory, а пишем собственный обработчик:
    @classmethod
    def produce(cls, words):
        if normalize(words[0]) == 'в' and re.fullmatch('\d+', words[1]) and words[2] == 'степени':
            return Token(cls.ttype, TokenInfo(cls, words, int(words[1])))
        return None


class ComplexPowerFactory(WordTokenFactory):
    need_words = (2,)
    ttype = "_POWER"
    rules = {2: ((Rule("в"), Rule("степени", M_SOURCE)),)}


class TerminatorFactory(WordTokenFactory):
    # звучит устрашающе, но это просто 'закрывающие' токены для степеней, дробей, и скобок
    need_words = (1,)
    ttype = "_STOP"
    rules = {1: ((Rule("всё"),), (Rule("стоп"),))}


class FractionFactory(WordTokenFactory):
    need_words = (1,)
    ttype = "_FRAC"
    rules = {1: ((Rule("дробь"),),)}


class FractionNumeratorFactory(WordTokenFactory):
    need_words = (1,)
    ttype = "_FRACNUM"
    rules = {1: ((Rule("сверху"),), (Rule("числитель"),))}


class FractionDenominatorFactory(WordTokenFactory):
    need_words = (1,)
    ttype = "_FRACDENOM"
    rules = {1: ((Rule("снизу"),), (Rule("знаменатель"),))}


class SimpleBracketFactory(WordTokenFactory):
    need_words = (2,)
    ttype = "_SBRACKET"
    rules = {2: ((Rule("в"), Rule("скобках", M_SOURCE)),)}


class RelFactory(WordTokenFactory):
    need_words = (1, 2, 3)
    ttype = "REL"
    rules = {1: ((Rule("больше", M_SOURCE), '>'), (Rule("меньше", M_SOURCE), '<'), (Rule("равно", M_SOURCE), '==')),
             2: ((Rule("не", M_SOURCE), Rule("равно", M_SOURCE), '!='),), 3: (
            (Rule("больше", M_SOURCE), Rule("или", M_SOURCE), Rule("равно", M_SOURCE), '>='),
            (Rule("меньше", M_SOURCE), Rule("или", M_SOURCE), Rule("равно", M_SOURCE), '<='))}


class ConstantFactory(TokenFactory):
    need_words = (1,)
    ttype = "CONST"

    @classmethod
    def produce(cls, words):
        if re.fullmatch('\d+(/\d+)?', words[0]):
            if '/' not in words[0]:
                return Token(cls.ttype, TokenInfo(cls, words, int(words[0])))
            else:
                return Token(cls.ttype, TokenInfo(cls, words, tuple(int(i) for i in words[0].split('/'))))
        else:
            return None


class VariableFactory(TokenFactory):
    need_words = (1,)
    ttype = "VAR"

    @classmethod
    def produce(cls, words):
        if (tmp := normalize(words[0])) in {'икс', 'игрек', 'зет'}:
            return Token(cls.ttype, TokenInfo(cls, words, {'икс': 'x', 'игрек': 'y', 'зет': 'z'}[tmp]))
        else:
            return None


factories = [AddFactory, SubFactory, MulFactory, DivFactory, SimplePowerFactory, NumericPowerFactory,
             ComplexPowerFactory, FractionFactory, FractionNumeratorFactory, FractionDenominatorFactory, RelFactory,
             TerminatorFactory, SimpleBracketFactory, ConstantFactory, VariableFactory]


# "Кастомный" токенайзер (лексер), для того чтобы использовать мощь PyMorphy2
class WordTokenizer(Lexer):
    def __init__(self, lexer_conf):
        pass

    # According to Lark's rules using generator protocol and yield instead of return
    # Don't worry about PyCharm warnings,
    # it's normal that this function doesn't satisfy signature from base class
    # Из-за правил Lark'а используем протокол генератора: yield вместо return
    # Не обращайте внимания на предупреждения PyCharm'а относительно неверной сигнатуры функции,
    # так рекомендовано в документации Lark
    def lex(self, command):
        words = command.split()
        i = 0
        while i < len(words):
            flag = False
            for factory in factories:
                for words_num in reversed(factory.need_words):
                    if (i + words_num <= len(words)) and (token := factory.produce(words[i:i + words_num])):
                        i += words_num
                        flag = True
                        yield token
                        break
                if flag:
                    break
            if not flag:
                raise CustomLexerError("Can't tokenize")


class CustomLexerError(Exception):
    pass


# создаём объект парсера, в 'grammar.lark' хранится грамматика
parser = Lark(open('grammar.lark', 'r', encoding='utf-8'), start="formula", lexer=WordTokenizer)


# Для локальных тестов:
# if __name__ == "__main__":
#    command = 'в скобках 8 на икс всё плюс дробь дробь сверху 5 снизу 7 всё плюс 5/7 не равно 1000'
#    tree = parser.parse(command)
#    print(tree.pretty())


# для отладки работы следующих двух функций
# раскомментируйте print для трассировки обработки дерева
def dpr(obj):
    # print(obj)
    return obj


# большая функция для получения математической ASCII-строки
def ast_to_simple_math(ob):
    if type(ob) == Token:
        return dpr('(' + '/'.join(str(i) for i in ob.value.value) + ')') if ob.value.ttype == "CONST" and type(
            ob.value.value) == tuple else dpr(str(ob.value.value))
    elif type(ob) == Tree:
        if str(ob.data) == "formula":
            return dpr(' '.join(ast_to_simple_math(ch) for ch in ob.children))
        elif str(ob.data) == "add":
            return dpr(' + '.join(ast_to_simple_math(ch) for ch in ob.children))
        elif str(ob.data) == "mul":
            return dpr(' * '.join(ast_to_simple_math(ch) for ch in ob.children))
        elif str(ob.data) == 'sub':
            return dpr(' - '.join(ast_to_simple_math(ch) for ch in ob.children))
        elif str(ob.data) == 'div':
            return dpr(' / '.join(ast_to_simple_math(ch) for ch in ob.children))
        elif str(ob.data) == 'complex_power':
            return dpr(' ^ '.join((ast_to_simple_math(ob.children[0]), '(' + ast_to_simple_math(ob.children[1]) + ')')))
        elif str(ob.data) == 'simple_power':
            return dpr(' ^ '.join((ast_to_simple_math(ob.children[0]), ast_to_simple_math(ob.children[1]))))
        elif str(ob.data) == 'in_brackets':
            return dpr('(' + ast_to_simple_math(ob.children[0]) + ')')
        elif str(ob.data) == 'frac':
            return dpr('frac(' + ast_to_simple_math(ob.children[0]) + ' / ' + ast_to_simple_math(ob.children[1]) + ')')
        elif str(ob.data) in {'fracnum', 'fracdenom'}:
            return dpr('(' + ast_to_simple_math(ob.children[0]) + ')')
        elif str(ob.data) == 'neg':
            return dpr('-' + ast_to_simple_math(ob.children[0]))


# большая функция для получения математической latex-строки
def ast_to_latex(ob):
    if type(ob) == Token:
        if ob.value.ttype == "CONST" and type(ob.value.value) == tuple:
            return dpr(r'\frac' + '{' + str(ob.value.value[0]) + '}{' + str(ob.value.value[1]) + '}')
        elif ob.value.ttype == 'REL' and ob.value.value in ['!=', '>=', '<=', '==']:
            return dpr({'!=': r'\neq ', '<=': r'\leq ', '>=': r'\geq ', '==': '='}[ob.value.value])
        else:
            return dpr(str(ob.value.value))
    elif type(ob) == Tree:
        if str(ob.data) == "formula":
            return dpr(''.join(ast_to_latex(ch) for ch in ob.children))
        elif str(ob.data) == "add":
            return dpr('+'.join(ast_to_latex(ch) for ch in ob.children))
        elif str(ob.data) == "mul":
            return dpr(r'\cdot '.join(ast_to_latex(ch) for ch in ob.children))
        elif str(ob.data) == 'sub':
            return dpr('-'.join(ast_to_latex(ch) for ch in ob.children))
        elif str(ob.data) == 'div':
            return dpr(':'.join(ast_to_latex(ch) for ch in ob.children))
        elif str(ob.data) in {'complex_power', 'simple_power'}:
            return dpr('^'.join((ast_to_latex(ob.children[0]) if type(ob.children[0]) == Token else '(' + ast_to_latex(
                ob.children[0]) + ')', '{' + ast_to_latex(ob.children[1]) + '}')))
        elif str(ob.data) == 'in_brackets':
            return dpr('(' + ast_to_latex(ob.children[0]) + ')')
        elif str(ob.data) == 'frac':
            return dpr(r'\frac' + ast_to_latex(ob.children[0]) + ast_to_latex(ob.children[1]))
        elif str(ob.data) in {'fracnum', 'fracdenom'}:
            return dpr('{' + ast_to_latex(ob.children[0]) + '}')
        elif str(ob.data) == 'neg':
            return dpr('-' + ast_to_latex(ob.children[0]))


# создать сжатое бинарное представление АСТ
def ast_dump(ob: Tree) -> bytes:
    return dill.dumps(ob)


# загрузить из сжатого бинарного представления АСТ
def ast_load(bstr: bytes) -> Union[Tree, None]:
    try:
        return dill.loads(bstr)
    except Exception:
        print(f"ast_load: при загрузке данных произошла ошибка")
        return None


# главная функция модуля
def parse(formula) -> Union[tuple, None]:
    try:
        tree = parser.parse(formula)  # print(tree.pretty()) - поможет увидеть дерево
    except lark.exceptions.LarkError:
        print(f"parser.parse: ошибка парсера")
    except CustomLexerError:
        print(f"parser.parse: ошибка лексера")
    else:
        return ast_dump(tree), ast_to_latex(tree), ast_to_simple_math(tree)
    return None


# восстановление дерева и его представлений из сжатого бинарного
def restore(dumped_tree: bytes) -> Union[tuple, None]:
    tree = ast_load(dumped_tree)
    if tree is not None:
        return dumped_tree, ast_to_latex(tree), ast_to_simple_math(tree)
    return None
