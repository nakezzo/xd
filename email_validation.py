import json
import smtplib
import dns.resolver
import socket
from email_validator import validate_email, EmailNotValidError

def check_email_smtp(email):
    try:
        domain = email.split('@')[1]
        mx_records = dns.resolver.resolve(domain, 'MX')
        mx_record = mx_records[0].exchange.to_text()

        with smtplib.SMTP(timeout=10) as server:
            server.connect(mx_record)
            server.helo(server.local_hostname)
            server.mail('test@example.com')
            code, message = server.rcpt(email)
            print(f"SMTP response for {email}: {code} {message}")
            if code == 250:
                return True
    except Exception as e:
        print(f"SMTP check for {email} failed: {e}")
    return False

def validate_emails_from_file(filename="products.json"):
    """
    Reads emails from a JSON file, validates them, and adds a 'email_valid' field to each product.

    Args:
        filename (str): The name of the JSON file to read and overwrite.
    """
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            products = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"Error reading {filename}: {e}")
        return

    for product in products:
        email = product.get("email")
        if email:
            try:
                validation_result = validate_email(email, check_deliverability=True)
                if check_email_smtp(validation_result.email):
                    product['email_valid'] = True
                else:
                    product['email_valid'] = False
            except EmailNotValidError as e:
                product['email_valid'] = False
                print(f"Email '{email}' is not valid: {e}")
        else:
            product['email_valid'] = False

    try:
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(products, f, ensure_ascii=False, indent=2)
        print(f"Successfully updated {len(products)} products in {filename}")
    except IOError as e:
        print(f"Error writing to {filename}: {e}")

if __name__ == "__main__":
    validate_emails_from_file()
