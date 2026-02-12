import smtplib
import ssl
import os
import argparse
from pathlib import Path
from email.message import EmailMessage
from dotenv import load_dotenv


parser = argparse.ArgumentParser(
        description='Email client made in Python.'
)

parser.add_argument(
        '-m', '--message', metavar='message',
        required=True, help='Takes a sring or a file and then sends it.'
)

args = parser.parse_args()

dotenv_path = Path(__file__).resolve().parent.parent / '.env'


load_dotenv(dotenv_path)

sender_email = os.getenv('EMAIL_ADDRESS')
app_password = os.getenv('EMAIL_PASSWORD')

receiver_email = os.getenv('SENDER_EMAIL_ADDRESS') 
subject = "An Email from Python"
body = f"""
{args.message}

"""


msg = EmailMessage()
msg.set_content(body)
msg['Subject'] = subject
msg['From'] = sender_email
msg['To'] = receiver_email

try:

    context = ssl.create_default_context()
    


    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context) as server:
        server.login(sender_email, app_password)
        server.send_message(msg)

    print("Email sent successfully!")

except Exception as e:
    print(f"Error sending email: {e}")


