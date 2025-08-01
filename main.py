from dataclasses import dataclass
from typing import List, Tuple, Union, Optional
from formula_parser import normalize, parse
from flask import Flask, request
from db_dealer import DBDealer
from png_process import png_upload, png_delete, space_on_server, latex2png, images_on_server, no_image_id

app = Flask(__name__)
dbd = DBDealer("db/users_and_formulas.db")

# Тексты сообщений
hello_msg = """Вас приветствует навык "Математический помощник"!"""
help_msg = """Вот что я могу:
Новая формула <текст формулы> - добавить формулу
История формул - список уже вводимых Вами формул
Помощь - справка по командам
Хватит - выход из навыка
Давайте мне команды из списка, и я постараюсь их выполнить!
"""
what_next_msg = """Какие будут указания?"""
error_msg = """Я Вас не поняла, давайте чёткие команды."""
sucsess_parse_msg = """Новая формула успешно введена."""
error_formula_msg = """При обработке Вашей формулы произошла ошибка. 
Проверьте, всё ли правильно Вы говорите и попробуйте ещё раз. """
error_png_on_good_formula = """При загрузке картинки к вашей формуле произошла ошибка. 
Однако другие результаты удалось получить:"""
internal_error = """Произошла внутренняя ошибка. Попробуйте ещё."""


# Основная информация из запроса Алисы, чтобы не работать с json'овским dict'ом напрямую, что неудобно
@dataclass
class AliceRequest:
    ya_user_id: str
    command: str
    is_new_session: bool
    session_state: str


# Основная информация для ответа Алисе, причины те же, что и для AliceRequest.
# Поле session_state зарезервировано для использования в будущем.
@dataclass
class AliceResponse:
    text: str = ''  # обязательный
    tts: Optional[str] = None
    im_type: Optional[str] = None  # "big"|"list"|None
    # "big" соответствует "BigImage" Алисы, в списке картинок - одна картинка для карточки
    # "list" соответствует "ItemsList" Алисы, в списке картинок - много картинок,
    # но выбираются только последние пять из-за ограничений Алисы
    # None - нет картинок
    images: Optional[List[Tuple[str, str]]] = None  # (image_id, description)
    session_state: Optional[str] = None  # для будущего использования
    end_session: bool = False  # обязательный


# здесь - ничего сложного, всю работу делают handle_dialog, set_info и get_info
@app.route('/post', methods=['POST'])
def main():
    resp = set_info(handle_dialog(get_info(request.json)))
    resp["version"] = request.json["version"]
    return resp


# Обработка реплики пользователя
def handle_dialog(req):
    dbd.find_user(req.ya_user_id)  # есть ли пользователь в БД?
    if req.is_new_session:
        return handle_new_session(req.ya_user_id)  # делегируем задачу и возвращаем ответ
    words = req.command.split()
    if len(words) >= 2 and (normalize(words[0]), normalize(words[1])) == ("новый", "формула"):
        return handle_new_formula(req.ya_user_id, words)  # делегируем задачу и возвращаем ответ
    if words and words[0] == "история":
        return handle_history(req.ya_user_id, words)  # делегируем задачу и возвращаем ответ
    if words and words[0] == "очистить":
        for formula in dbd.get_history(req.ya_user_id):
            if formula[-1] is not None:
                png_delete(formula[-1])  # сервер Алисы тоже почистим, там храним только нужное
        dbd.clear_history(req.ya_user_id)  # чистим БД
        return AliceResponse("История очищена!")
    if words and words[0] == "хватит":
        for formula in dbd.get_history(req.ya_user_id):
            if formula[-1] is not None:
                png_delete(formula[-1])  # и в конце сессии тоже чистим сервер, чтобы не засорять его
        dbd.remove_user(req.ya_user_id)  # если пользователь постоянный, ничего не произойдёт,
        # а временный удалится вместе со своей историей
        return AliceResponse("До свидания!", end_session=True)
    if words and words[0] == "помощь":
        return AliceResponse(help_msg)
    return AliceResponse("Я Вас не поняла, повторите запрос.")


def handle_new_session(ya_user_id):
    history = dbd.get_history(ya_user_id)
    ans = []
    # догружаем на сервер Алисы нужные картинки
    for formula in history:
        image_id = formula[-1]
        if image_id is None and formula[-2] is not None:
            image_id = png_upload(formula[-2])
        ans.append(formula[:-1] + (image_id,))
    # и перезаписываем историю в БД, чтобы отразить изменения
    dbd.set_history(ya_user_id, ans)
    return AliceResponse(hello_msg + '\n' + help_msg + '\n' + what_next_msg)


def handle_new_formula(ya_user_id, words):
    # if что-то is None - сигнал ошибки, возвращаем соответствующий случаю ответ(*)
    if len(words) == 2:
        return AliceResponse(error_msg)  # пользователь сказал "новая формула", но не озвучил её текст
    parse_results = parse(' '.join(words[2:]))  # парсинг
    if parse_results is None:  # (*)
        return AliceResponse(error_formula_msg)
    image = latex2png(parse_results[1])  # картинка через API latex.codecogs.com
    if image is None:  # (*)
        dbd.new_formula(ya_user_id, (*parse_results, None, None))
        return AliceResponse(
            error_png_on_good_formula + '\nLaTex: ' + parse_results[1] + '\nASCII: ' + parse_results[2])
    parse_results = parse_results + (image,)
    image_id = png_upload(image)  # закинем на сервер Алисы
    if image_id is None:  # (*)
        dbd.new_formula(ya_user_id, (*parse_results, None))
        return AliceResponse(
            error_png_on_good_formula + '\nLaTex: ' + parse_results[1] + '\nASCII: ' + parse_results[2])
    dbd.new_formula(ya_user_id, (*parse_results, image_id))
    return AliceResponse((tmp := sucsess_parse_msg + '\nLaTex: ' + parse_results[1] + '\nASCII: ' + parse_results[2]),
                         None, 'big', [(image_id, tmp)])


def handle_history(ya_user_id, words):
    history = dbd.get_history(ya_user_id)  # история из БД
    ans = []
    for formula in history:
        image_id = formula[-1]
        if formula[-2] is None:
            ans.append((no_image_id, error_png_on_good_formula + '\nLaTex: ' + formula[1] + '\nASCII: ' + formula[2]))
        elif image_id is None:
            image_id = png_upload(formula[-2])  # дозакинем на сервер Алисы картинку, если её вдруг там нет
            if image_id is None:
                ans.append((image_id, error_png_on_good_formula + '\nLaTex: ' + formula[1] + '\nASCII: ' + formula[2]))
            else:
                ans.append((image_id, 'LaTex: ' + formula[1] + '\nASCII: ' + formula[2]))
        else:
            ans.append((image_id, 'LaTex: ' + formula[1] + '\nASCII: ' + formula[2]))
    if not ans:
        return AliceResponse("В истории ничего нет.")
    return AliceResponse("Вот ваша история: ", None, 'list', ans)


def get_info(json_info) -> Union[AliceRequest, None]:
    session = json_info["session"]
    request = json_info["request"]
    state = json_info.get("state", {"session": None})
    if request["type"] == "SimpleUtterance":
        return AliceRequest(session.get('user', {'user_id': "tmp_user_session" + session["session_id"]})['user_id'],
                            request['command'], session["new"], state["session"])
    else:
        return None


def set_info(resp: AliceResponse) -> Union[dict, None]:
    ans = {"response": {"text": "", "tts": "", "end_session": False}, "session_state": {"value": ""}}
    if resp.images and resp.im_type == 'big':  # одна картинка
        ans["response"]["text"] = "Что-то пошло не так!\nЗдесь должно было быть изображение."
        ans["response"]["card"] = {}
        ans["response"]["card"]["type"] = "BigImage"
        ans["response"]["card"]["image_id"] = resp.images[0][0]
        ans["response"]["card"]["description"] = resp.text
        ans["session_state"]["value"] = resp.session_state
        ans["response"]["end_session"] = resp.end_session
    elif resp.images and resp.im_type == 'list':  # много картинок
        ans["response"]["text"] = "Что-то пошло не так!\nЗдесь должны были быть изображения."
        ans["response"]["card"] = {}
        ans["response"]["card"]["type"] = "ItemsList"
        ans["response"]["card"]["items"] = [{"image_id": image[0], "description": image[1]} for image in
                                            resp.images[-5:]]
        ans["session_state"]["value"] = resp.session_state
        ans["response"]["end_session"] = resp.end_session
    else:  # нет картинок, только текст
        ans["response"]["text"] = resp.text
        ans["session_state"]["value"] = resp.session_state
        ans["response"]["end_session"] = resp.end_session
    return ans


if __name__ == '__main__':
    app.run()  # всё по умолчанию
