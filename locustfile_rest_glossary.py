"""
Locust тесты для REST API глоссария (glossary/)
Эндпоинты:
- GET /terms - список терминов
- GET /terms/{keyword} - получить термин
- POST /terms - создать термин
- PUT /terms/{keyword} - обновить термин
- DELETE /terms/{keyword} - удалить термин
"""

from locust import HttpUser, task, between, events
import random
import string


class GlossaryRestUser(HttpUser):
    """Пользователь для тестирования REST API глоссария"""
    
    wait_time = between(1, 3)  # Пауза между запросами: 1-3 секунды
    
    def on_start(self):
        """Инициализация при старте пользователя"""
        # Проверка health endpoint
        self.client.get("/terms")
    
    @task(3)
    def get_terms_list(self):
        """Получить список терминов (легкая операция)"""
        with self.client.get("/terms", catch_response=True, name="GET /terms") as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Unexpected status code: {response.status_code}")
    
    @task(2)
    def get_term_by_keyword(self):
        """Получить термин по ключевому слову (легкая операция)"""
        # Используем популярные термины для реалистичности
        keywords = ["api", "rest", "http", "json", "crud", "database", "server", "client"]
        keyword = random.choice(keywords)
        with self.client.get(f"/terms/{keyword}", catch_response=True, name="GET /terms/{keyword}") as response:
            if response.status_code in [200, 404]:  # 404 тоже нормально
                response.success()
            else:
                response.failure(f"Unexpected status code: {response.status_code}")
    
    @task(1)
    def create_term(self):
        """Создать новый термин (средняя трудоёмкость - запись в БД)"""
        # Генерируем уникальный keyword
        keyword = ''.join(random.choices(string.ascii_lowercase, k=8))
        payload = {
            "keyword": keyword,
            "definition": f"Test definition for {keyword}"
        }
        with self.client.post("/terms", json=payload, catch_response=True, name="POST /terms") as response:
            if response.status_code in [201, 400]:  # 400 если уже существует
                response.success()
                # Сохраняем keyword для дальнейшего использования
                self.keyword = keyword
            else:
                response.failure(f"Unexpected status code: {response.status_code}")
    
    @task(1)
    def update_term(self):
        """Обновить существующий термин (средняя трудоёмкость - обновление в БД)"""
        keywords = ["api", "rest", "http", "json"]
        keyword = random.choice(keywords)
        payload = {
            "definition": f"Updated definition for {keyword}"
        }
        with self.client.put(f"/terms/{keyword}", json=payload, catch_response=True, name="PUT /terms/{keyword}") as response:
            if response.status_code in [200, 404]:  # 404 если не найден
                response.success()
            else:
                response.failure(f"Unexpected status code: {response.status_code}")
    
    @task(1)
    def delete_term(self):
        """Удалить термин (легкая операция - удаление из БД)"""
        # Используем случайные термины, которые могли быть созданы
        keywords = ["api", "rest", "test"]
        keyword = random.choice(keywords)
        with self.client.delete(f"/terms/{keyword}", catch_response=True, name="DELETE /terms/{keyword}") as response:
            if response.status_code in [204, 404]:  # 204 успех, 404 не найден
                response.success()
            else:
                response.failure(f"Unexpected status code: {response.status_code}")