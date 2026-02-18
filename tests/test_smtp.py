import os
from dotenv import load_dotenv
from src.vipermutt.backend.smtp_client import Session

load_dotenv()

EMAIL = os.getenv('VMP_EMAIL')
PASSWORD = os.getenv('VMP_PASSWORD')
TEST_RECEIVER = os.getenv('VMP_TEST_EMAIL')

assert all([EMAIL, PASSWORD, TEST_RECEIVER]), 'Missing .env vars'

session = Session()
session.login(EMAIL, PASSWORD)
session.send_email('vipermutt test', 'meow meow meow meow', TEST_RECEIVER)
print("✅ Backend works!")
session.smtp_server.quit()

