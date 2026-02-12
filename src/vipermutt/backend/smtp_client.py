import smtplib
import ssl


class Session:
    def __init__(self) -> None:
        self.email = None
        self.smtp_server = None

    def login(self, email: str, password: str, host='smtp.gmail.com', port=456):
        self.email = email
        self.smtp_server = host

        try:
            context = ssl.create_default_context()

            with smtplib.SMTP_SSL(host, port, context=context) as server:
                server.login(self.email, password)
        except Exception as e:
            print(f'Error sending email: {e}')


        


