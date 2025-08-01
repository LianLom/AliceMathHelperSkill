from io import BytesIO
from typing import Union, Tuple

import requests
import json

from PIL import Image
from PIL.PngImagePlugin import PngInfo

no_image_id = "опционально, id изображения-заглушки"  # изображение "нет изображения"
oAuth = "OAuth ключ"
skill_id = "строка с id"  # id навыка
nh, nw = 688 - 50, 1552 - 50

# получение изображения по LaTex-форме через API latex.codecogs.com
# \bg{white}\dpi{600} - LaTex-команды по настройке внешнего вида изображения
# возвращает png или None (в случае ошибки)
# returns png
def latex2png(latex) -> Union[bytes, None]:
    # сначала быстрый рендер чтобы прикинуть размер
    dpi = 200
    url = "https://latex.codecogs.com/png.latex?\\bg{white}\\dpi" + f"{{{dpi}}}" + latex
    resp = requests.get(url)
    if not resp:
        print(f'latex2png: Ошибка выполнения запроса {resp.url}; http-статус {resp.status_code}({resp.reason})')
        return None
    # print(resp.content)
    draft = Image.open(BytesIO(resp.content))
    h, w = draft.height, draft.width
    scale = min(nh / h, nw / w)
    dpi = int(dpi * scale)
    url = "https://latex.codecogs.com/png.latex?\\bg{white}\\dpi" + f"{{{dpi}}}" + latex
    resp = requests.get(url)
    if not resp:
        print(f'latex2png: Ошибка выполнения запроса {resp.url}; http-статус {resp.status_code}({resp.reason})')
        return None
    # with open('first.png', 'wb') as file:
    #    file.write(resp.content)
    img = Image.open(BytesIO(resp.content))
    print("ATTENTION", img.mode)
    tmp = Image.new(img.mode, (nw + 50, nh + 50), color="white")
    tmp.paste(img, ((nw + 50 - img.width) // 2, (nh + 50 - img.height) // 2))
    result = BytesIO()
    tmp.putpalette(img.getpalette())
    tmp.save(result, 'PNG')
    data = result.getvalue()
    if len(data) < 1024: # у Яндекса ограничение больше 1 Кб
        info = PngInfo()
        info.add(b"pfIL", b"f" * (1024 - len(data)), True)
        result = BytesIO()
        tmp.save(result, 'PNG', pnginfo=info)
    # with open('second.png', 'wb') as file:
    #    file.write(result.getvalue())
    return result.getvalue()

# загрузка изображения на сервер Алисы
# возвращает png_id в случае успеха и None при ошибке
# returns png_id on sucsess and None on fail
def png_upload(png) -> Union[str, None]:
    files = [('file', ('file.png', BytesIO(png), 'image/png'))]
    url = f"https://dialogs.yandex.net/api/v1/skills/{skill_id}/images"
    headers = {'Authorization': oAuth}
    response = requests.post(url, files=files, headers=headers, data={})
    if not response:
        print(
            f'png_upload: Ошибка выполнения запроса {response.url}; http-статус {response.status_code}({response.reason})')
        return None
    json_response = response.json()
    return json_response['image']['id']


# возвращает True в случае успеха и False при ошибке
# returns True on sucsess and False on fail
def png_delete(png_id) -> bool:
    url = f"https://dialogs.yandex.net/api/v1/skills/{skill_id}/images/{png_id}"
    headers = {'Authorization': oAuth}
    response = requests.delete(url, headers=headers, data={})
    if not response:
        print(
            f'png_delete: Ошибка выполнения запроса {response.url}; http-статус {response.status_code}({response.reason})')
        return False
    return True


# возвращает кортеж(остаток_места_на_сервере, использовано_места) в случае успеха или None в случае ошибки
# returns tuple(total_rest_space, used_space) on sucsess and None on fail
def space_on_server() -> Union[Tuple[int, int], None]:
    url = f"https://dialogs.yandex.net/api/v1/status"
    headers = {'Authorization': oAuth}
    response = requests.get(url, headers=headers)
    if not response:
        print(
            f'space_on_server: Ошибка выполнения запроса {response.url}; http-статус {response.status_code}({response.reason})')
        return None
    json_response = response.json()
    return tuple(json_response['images']['quota'][key] for key in ['total', 'used'])


# возвращает список id изображений на сервере, который может быть пустым; в случае ошибки, как обычно - None
# returns images id list on sucsess and None on fail
def images_on_server() -> Union[Tuple[str], None]:
    url = f"https://dialogs.yandex.net/api/v1/skills/{skill_id}/images"
    headers = {'Authorization': oAuth}
    response = requests.get(url, headers=headers)
    if not response:
        print(
            f'space_on_server: Ошибка выполнения запроса {response.url}; http-статус {response.status_code}({response.reason})')
        return None
    json_response = response.json()
    return tuple(image["id"] for image in json_response["images"]) if json_response["total"] else tuple()
