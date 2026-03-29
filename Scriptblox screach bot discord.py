import asyncio
import hashlib
import logging
import re
import requests
import discord
from discord.ext import commands

# ================= CONFIG =================
BOT_TOKEN = "MTQ4NzcyMzk3NTgyNzAwMTQwNQ.G_EzNi.ACJsYcxaRhFz6MRpn0GT_ZbzZVmWIOcY6GVPWM"  # Вставь сюда свой токен
PASTEBIN_API_KEY = "y7uWfuOF05e_GrL96ScpehIT5vMY94Bo"  # Вставь сюда свой ключ Pastebin API

SCRIPTBLOX_API = "https://scriptblox.com/api/script/search"

HEADERS = {
    "User-Agent": "Mozilla/5.0"
}

SEARCH_CACHE = {}

# ================= LOGGING =================
logging.basicConfig(level=logging.INFO)

# ================= DISCORD =================
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

# ================= UTILS =================
def _make_query_id(query: str) -> str:
    return hashlib.md5(query.encode()).hexdigest()[:12]

def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()

def _sanitize_code(text: str) -> str:
    return (text or "").replace("```", "``\u200b`")

# ================= RANK =================
def rank_scripts(scripts, query):
    q = _normalize(query)
    tokens = [t for t in re.split(r"\W+", q) if t]
    ranked = []

    for idx, script in enumerate(scripts):
        title = _normalize(script.get("title", ""))
        game = _normalize(script.get("game", {}).get("name", ""))
        raw = _normalize(script.get("script", ""))

        haystack = f"{title} {game} {raw}"
        score = 0

        if q in haystack:
            score += 10

        for t in tokens:
            if t in title:
                score += 4
            if t in game:
                score += 3
            if t in haystack:
                score += 1

        views = script.get("views", 0)
        ranked.append((score, views, idx, script))

    ranked.sort(key=lambda x: (-x[0], -x[1], x[2]))
    return [x[3] for x in ranked]

# ================= SEARCH =================
def search_scripts(query):
    try:
        res = requests.get(
            SCRIPTBLOX_API,
            params={"q": query, "max": 15},
            headers=HEADERS,
            timeout=10
        )
        data = res.json()
        scripts = data.get("result", {}).get("scripts", [])
        return rank_scripts(scripts, query)
    except Exception as e:
        logging.error(e)
        return []

# ================= PASTEBIN =================
def upload_to_pastebin(code, title="Script"):
    try:
        data = {
            "api_dev_key": PASTEBIN_API_KEY,
            "api_option": "paste",
            "api_paste_code": code,
            "api_paste_name": title,
            "api_paste_private": 1,
        }

        res = requests.post(
            "https://pastebin.com/api/api_post.php",
            data=data,
            timeout=10
        )

        if "pastebin.com" in res.text:
            paste_id = res.text.strip().split("/")[-1]
            return f"https://pastebin.com/raw/{paste_id}"
        return None

    except Exception as e:
        logging.error(e)
        return None

# ================= EMBED =================
def build_embed(script):
    title = script.get("title", "No title")
    game = script.get("game", {}).get("name", "Unknown")
    code = script.get("script", "")[:1500]

    is_key_required = script.get("key", False)
    key_status = "🔒 Key Required" if is_key_required else "✅ Keyless / No Key"

    embed = discord.Embed(
        title=title,
        description=f"```lua\n{_sanitize_code(code)}\n```",
        color=0x5865F2
    )

    embed.add_field(name="🎮 Game", value=game, inline=True)
    embed.add_field(name="🔑 Key", value=key_status, inline=True)

    return embed

# ================= VIEW =================
class ScriptView(discord.ui.View):
    def __init__(self, query_id, index, message=None):
        super().__init__(timeout=300)
        self.query_id = query_id
        self.index = index
        self.message = message

    async def refresh_message(self, interaction, new_index):
        if self.message:
            try:
                await self.message.delete()
            except Exception:
                pass
        await send_script(interaction.channel, self.query_id, new_index)

    @discord.ui.button(label="◀️ Prev", style=discord.ButtonStyle.gray)
    async def prev(self, interaction: discord.Interaction, button):
        await interaction.response.defer()
        await self.refresh_message(interaction, self.index - 1)

    @discord.ui.button(label="Next ▶️", style=discord.ButtonStyle.gray)
    async def next(self, interaction: discord.Interaction, button):
        await interaction.response.defer()
        await self.refresh_message(interaction, self.index + 1)

    @discord.ui.button(label="📋 Copy script", style=discord.ButtonStyle.green)
    async def copy(self, interaction: discord.Interaction, button):
        await interaction.response.defer()

        data = SEARCH_CACHE.get(self.query_id)
        if not data:
            await interaction.followup.send("❌ Search expired")
            return

        script = data["scripts"][self.index]

        msg = await interaction.followup.send("⏳ Uploading to Pastebin RAW...")

        url = await asyncio.to_thread(
            upload_to_pastebin,
            script.get("script", ""),
            script.get("title", "Script")
        )

        if url:
            await msg.edit(content=f"📋 {url}")
        else:
            await msg.edit(content="❌ Error uploading")

# ================= SEND =================
async def send_script(channel, query_id, index):
    data = SEARCH_CACHE.get(query_id)
    if not data:
        await channel.send("❌ Search expired")
        return

    scripts = data["scripts"]
    index = max(0, min(index, len(scripts)-1))
    script = scripts[index]

    embed = build_embed(script)
    view = ScriptView(query_id, index)
    msg = await channel.send(embed=embed, view=view)
    view.message = msg

# ================= COMMANDS =================
@bot.command()
async def get(ctx):
    await ctx.reply("🎩 Magic Scripts Bot!\nType any game name to search scripts.", mention_author=False)

@bot.command()
async def help(ctx):
    await ctx.reply(
        "📖 Commands:\n"
        "!get - Start bot\n"
        "!help - Show help\n\n"
        "Just type game name to search scripts.",
        mention_author=False
    )

# ================= EVENTS =================
@bot.event
async def on_message(message):
    if message.author.bot:
        return

    q = message.content.strip()
    if not q:
        return

    # ЕСЛИ ЭТО КОМАНДА → НЕ ИЩЕМ
    if q.startswith("!"):
        await bot.process_commands(message)
        return

    msg = await message.reply(f"🔍 Searching {q}...")
    scripts = await asyncio.to_thread(search_scripts, q)

    if not scripts:
        await msg.edit(content="❌ Not found")
        return

    await msg.delete()

    qid = _make_query_id(q)
    SEARCH_CACHE[qid] = {"scripts": scripts}

    await send_script(message.channel, qid, 0)

    await bot.process_commands(message)

# ================= RUN =================
print("Bot starting...")
bot.run(BOT_TOKEN)