import telebot
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, quote_plus
import time
from io import StringIO

# ===== Telegram Bot Token =====
TOKEN = "8122828752:AAEutebe6wqDCgxygi3zFy6KnB7AIGNmqeM"
bot = telebot.TeleBot(TOKEN)

BASE_URL = "https://toonworld4all.me"
HEADERS = {"User-Agent": "Mozilla/5.0"}

# Temporary storage for uploaded files per user
# Structure: {chat_id: {"files": {file_id: [links]}, "last": file_id}}
user_files = {}

# ===== Helper functions =====
def normalize(text):
    if text:
        return text.lower().replace(" ", "").replace("-", "").replace("_", "")
    return ""

def send_links_from_list(chat_id, links, numbers):
    selected_links = [(num, links[num - 1]) for num in numbers]  # Tuple (number, link)
    header = f"**Sending links {numbers[0]} to {numbers[-1]} ({len(selected_links)} links):**\n\n"
    MAX_CHARS = 3000
    buffer = header
    for num, link in selected_links:
        line = f"{num}. `{link}`\n"
        if len(buffer) + len(line) > MAX_CHARS:
            bot.send_message(chat_id, buffer, parse_mode="Markdown")
            buffer = ""
        buffer += line
    if buffer:
        bot.send_message(chat_id, buffer, parse_mode="Markdown")

# ===== Start Command =====
@bot.message_handler(commands=['start'])
def start(message):
    bot.reply_to(message,
        "Hello! Send /search followed by the anime name.\n"
        "Example:\n/search Doraemon\n\n"
        "Or send a .txt file of links and then reply to it with /send 1 or /send 1to5 to get specific links.\n"
        "If you don't reply, /send will use the last uploaded file automatically."
    )

# ===== Search Command =====
@bot.message_handler(commands=['search'])
def search(message):
    query = message.text.replace("/search", "").strip()
    if not query:
        bot.reply_to(message, "Please provide a name to search.\nExample:\n/search Doraemon")
        return

    sent_msg = bot.send_message(
        message.chat.id,
        f"```\n[+] Processing\nAnime: {query}\n```",
        parse_mode="Markdown"
    )

    search_query_encoded = quote_plus(query)
    links = set()
    page = 1

    while True:
        bot.edit_message_text(
            chat_id=sent_msg.chat.id,
            message_id=sent_msg.message_id,
            text=f"```\n[+] Processing\nAnime: {query}\n[+] Scraping page {page}...\nLinks found so far: {len(links)}\n```",
            parse_mode="Markdown"
        )

        url = f"{BASE_URL}/?s={search_query_encoded}" if page == 1 else f"{BASE_URL}/?s={search_query_encoded}&paged={page}"
        try:
            r = requests.get(url, headers=HEADERS, timeout=10)
            if r.status_code != 200:
                break
        except Exception:
            break

        soup = BeautifulSoup(r.text, "html.parser")
        posts_found = 0
        for a in soup.find_all("a"):
            href = a.get("href")
            if href and normalize(query) in normalize(href):
                full_link = urljoin(BASE_URL, href)
                if full_link not in links:
                    links.add(full_link)
                    posts_found += 1

        if posts_found == 0:
            break
        page += 1
        time.sleep(1)

    if not links:
        bot.edit_message_text(chat_id=sent_msg.chat.id, message_id=sent_msg.message_id,
                              text=f"```\n[!] No results found for '{query}'.\n```",
                              parse_mode="Markdown")
        return

    bot.edit_message_text(chat_id=sent_msg.chat.id, message_id=sent_msg.message_id,
                          text=f"```\n[✓] Scraping completed!\nTotal links found: {len(links)}\nFile: {query}.txt\n```",
                          parse_mode="Markdown")

    # Send file and store links
    file_content = "\n".join(sorted(links))
    file = StringIO(file_content)
    file.name = f"{query}.txt"
    sent_file = bot.send_document(message.chat.id, file)
    # Store links under the sent file ID
    if message.chat.id not in user_files:
        user_files[message.chat.id] = {"files": {}, "last": None}
    user_files[message.chat.id]["files"][sent_file.document.file_id] = sorted(links)
    user_files[message.chat.id]["last"] = sent_file.document.file_id

# ===== Handle uploaded text file =====
@bot.message_handler(content_types=['document'])
def handle_file(message):
    if message.document.mime_type == "text/plain":
        file_info = bot.get_file(message.document.file_id)
        downloaded_file = bot.download_file(file_info.file_path)
        content = downloaded_file.decode("utf-8").splitlines()
        if message.chat.id not in user_files:
            user_files[message.chat.id] = {"files": {}, "last": None}
        user_files[message.chat.id]["files"][message.document.file_id] = content
        user_files[message.chat.id]["last"] = message.document.file_id
        bot.reply_to(message,
                     f"File received with {len(content)} links.\n"
                     "Reply to any file with /send 1 or /send 1to5 to get specific links.\n"
                     "Or just type /send 1 or /send 1to5 to use the last uploaded file."
                     )

# ===== Send Command =====
@bot.message_handler(commands=['send'])
def send(message):
    args = message.text.replace("/send", "").strip()
    if not args:
        bot.reply_to(message, "Please provide numbers. Example: /send 1 or /send 1to5")
        return

    chat_id = message.chat.id
    file_id = None

    # If reply, use replied file
    if message.reply_to_message and message.reply_to_message.document:
        file_id = message.reply_to_message.document.file_id
    else:
        # fallback: last uploaded file
        if chat_id in user_files:
            file_id = user_files[chat_id].get("last")
        if not file_id:
            bot.reply_to(message, "No file found. Please reply to a file or upload one first.")
            return

    links = user_files.get(chat_id, {}).get("files", {}).get(file_id)
    if not links:
        bot.reply_to(message, "No links found for this file.")
        return

    # Parse numbers or range
    numbers = []
    if "to" in args:
        try:
            start, end = map(int, args.split("to"))
            numbers = list(range(start, end + 1))
        except:
            bot.reply_to(message, "Invalid range. Example: /send 1to5")
            return
    else:
        if args.isdigit():
            numbers = [int(args)]
        else:
            bot.reply_to(message, "Invalid input. Example: /send 1 or /send 1to5")
            return

    # Validate
    for num in numbers:
        if num < 1 or num > len(links):
            bot.reply_to(message, f"Invalid number {num}. Please enter between 1 and {len(links)}")
            return

    # Send links
    send_links_from_list(chat_id, links, numbers)

# ===== Extract Command =====
@bot.message_handler(commands=['extract'])
def extract(message):
    args = message.text.replace("/extract", "").strip()
    if not args.isdigit():
        bot.reply_to(message, "Please provide the link number. Example: /extract 1")
        return

    index = int(args) - 1
    all_links = []
    for file_links in user_files.get(message.chat.id, {}).get("files", {}).values():
        all_links.extend(file_links)

    if not all_links:
        bot.reply_to(message, "No links available. Please send a .txt file or use /search first.")
        return

    if index < 0 or index >= len(all_links):
        bot.reply_to(message, f"Invalid number. Please enter between 1 and {len(all_links)}")
        return

    target_url = all_links[index]
    bot.reply_to(message, f"Fetching Watch/Download links from:\n{target_url}")

    try:
        r = requests.get(target_url, headers=HEADERS, timeout=10)
        if r.status_code != 200:
            bot.send_message(message.chat.id, "Failed to fetch page.")
            return

        soup = BeautifulSoup(r.text, "html.parser")
        episode_links = set()
        for a in soup.find_all("a"):
            href = a.get("href")
            text = a.text.strip().lower()
            if href and ("watch" in text or "download" in text):
                full_link = urljoin(BASE_URL, href)
                episode_links.add(full_link)

        if not episode_links:
            bot.send_message(message.chat.id, "No Watch/Download links found on this page.")
            return

        # Send as text file if many links
        if len(episode_links) > 10:
            file_content = "\n".join(sorted(episode_links))
            file = StringIO(file_content)
            file.name = f"episodes_{index+1}.txt"
            bot.send_document(message.chat.id, file)
        else:
            bot.send_message(message.chat.id, "\n".join(sorted(episode_links)))

    except Exception as e:
        bot.send_message(message.chat.id, f"Error fetching page: {e}")

# ===== Run the bot =====
print("Bot is running...")
bot.infinity_polling()