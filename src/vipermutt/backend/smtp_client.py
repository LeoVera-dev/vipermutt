import smtplib
import ssl
from email.mime.text import MIMEText


class Session:
    def __init__(self) -> None:
        self.email = None
        self.smtp_server = None

    def login(self, email: str, password: str, host='smtp.gmail.com', port=465):
        self.email = email

        context = ssl.create_default_context()
        self.smtp_server = smtplib.SMTP_SSL(host, port, context=context)
        self.smtp_server.login(email, password)

    def send_email(self, subject: str, body: str, receiver_email: str):

        msg = MIMEText(body, 'plain')
        msg['Subject'] = subject
        msg['From'] = self.email
        msg['To'] = receiver_email

        text = msg.as_string()
        self.smtp_server.sendmail(self.email, receiver_email, text)








        



