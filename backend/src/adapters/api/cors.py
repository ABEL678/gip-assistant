"""CORS-проводка API: только явные origin'ы фронта и credentials.

Вынесено из `main.py` в отдельную функцию, чтобы тесты cross-origin
(`test_auth_cross_origin.py`) поднимали ровно ту же проводку на своём
`FastAPI()`: политика CORS, проверенная на копии настроек в тесте, ничего
не доказывает про прод.

Правила (решение владельца «cross-origin поддержать по-настоящему»):

- `allow_origins` — только конкретные origin'ы из `CORS_ORIGINS`, никогда
  `*`: с `allow_credentials=True` браузер отвергает ответ с
  `Access-Control-Allow-Origin: *`, а refresh-cookie как раз отправляется
  с учётными данными. Запрет `*` проверяется ещё и на старте
  (`validate_auth_cookie_config`), потому что здесь он был бы молчаливым;
- `allow_credentials=True` — без этого браузер не сохранит `Set-Cookie` и
  не приложит cookie к `refresh`/`logout` на кросс-origin запросе;
- `allow_methods`/`allow_headers` — `*`: preflight `POST` с заголовком
  `Content-Type: application/json` должен проходить, а CSRF-защита
  (`origin_guard`) работает на уровне роутов, не CORS.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.src.config import Settings


def configure_cors(app: FastAPI, app_settings: Settings) -> None:
    """Подключить CORS с credentials и явным белым списком origin'ов."""
    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
