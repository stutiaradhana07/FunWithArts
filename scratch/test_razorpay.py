import razorpay

import os

KEY_ID = os.environ['RAZORPAY_KEY_ID']
KEY_SECRET = os.environ['RAZORPAY_KEY_SECRET']
if not KEY_ID.startswith('rzp_test_'):
    raise RuntimeError('Use a test account.')

try:
    print("Initializing client...")
    client = razorpay.Client(auth=(KEY_ID, KEY_SECRET))
    
    print("Attempting to create a test order of 100 paise...")
    order = client.order.create({
        "amount": 100,
        "currency": "INR",
        "receipt": "test_receipt_123"
    })
    print("SUCCESS! Created order:", order)
except Exception as e:
    print("FAILURE! Error type:", type(e))
    print("Error message:", str(e))
