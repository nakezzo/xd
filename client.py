from telethon import TelegramClient

api_id = 2040
api_hash = 'b18441a1ff607e10a989891a5462e627'

client = TelegramClient('my_session', api_id, api_hash)

async def main():
    await client.start()
    print("Session created ✅")

with client:
    client.loop.run_until_complete(main())
