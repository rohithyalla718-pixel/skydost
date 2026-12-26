"""Apps, sites and site sections SkyDost knows how to open."""

# app key -> (executable names to look for, process image name, spoken name)
APPS = {
    "chrome": (["chrome.exe"], "chrome.exe", "Chrome"),
    "brave": (["brave.exe"], "brave.exe", "Brave"),
    "edge": (["msedge.exe"], "msedge.exe", "Microsoft Edge"),
    "firefox": (["firefox.exe"], "firefox.exe", "Firefox"),
    "zoom": (["zoom.exe"], "zoom.exe", "Zoom"),
    "teams": (["ms-teams.exe", "teams.exe"], "ms-teams.exe", "Teams"),
    "notepad": (["notepad.exe"], "notepad.exe", "Notepad"),
    "calculator": (["calc.exe"], "CalculatorApp.exe", "Calculator"),
    "explorer": (["explorer.exe"], "explorer.exe", "File Explorer"),
    "paint": (["mspaint.exe"], "mspaint.exe", "Paint"),
    "word": (["winword.exe"], "WINWORD.EXE", "Word"),
    "excel": (["excel.exe"], "EXCEL.EXE", "Excel"),
    "powerpoint": (["powerpnt.exe"], "POWERPNT.EXE", "PowerPoint"),
    "vscode": (["code.cmd", "code.exe"], "Code.exe", "Visual Studio Code"),
    "cmd": (["cmd.exe"], "cmd.exe", "Command Prompt"),
    "taskmgr": (["taskmgr.exe"], "Taskmgr.exe", "Task Manager"),
    "spotify": (["spotify.exe"], "Spotify.exe", "Spotify"),
    "settings": (["SystemSettings.exe"], "SystemSettings.exe", "Settings"),
}

# site key -> display, home url, title hints, sections {name: (url, hints)}
SITES = {
    "linkedin": {
        "name": "LinkedIn", "home": "https://www.linkedin.com/feed/",
        "hints": ["linkedin"],
        "sections": {
            "messages": ("https://www.linkedin.com/messaging/", ["messaging", "linkedin"]),
            "notifications": ("https://www.linkedin.com/notifications/", ["notifications", "linkedin"]),
            "jobs": ("https://www.linkedin.com/jobs/", ["jobs", "linkedin"]),
            "network": ("https://www.linkedin.com/mynetwork/", ["network", "linkedin"]),
            "home": ("https://www.linkedin.com/feed/", ["linkedin"]),
        }},
    "gmail": {
        "name": "Gmail", "home": "https://mail.google.com/mail/u/0/#inbox",
        "hints": ["gmail", "inbox"],
        "sections": {
            "messages": ("https://mail.google.com/mail/u/0/#inbox", ["inbox", "gmail"]),
            "sent": ("https://mail.google.com/mail/u/0/#sent", ["sent", "gmail"]),
            "compose": ("https://mail.google.com/mail/u/0/?fs=1&tf=cm", ["compose", "gmail"]),
        }},
    "youtube": {
        "name": "YouTube", "home": "https://www.youtube.com/",
        "hints": ["youtube"],
        "sections": {
            "subscriptions": ("https://www.youtube.com/feed/subscriptions", ["subscriptions", "youtube"]),
            "history": ("https://www.youtube.com/feed/history", ["history", "youtube"]),
            "trending": ("https://www.youtube.com/feed/trending", ["trending", "youtube"]),
            "shorts": ("https://www.youtube.com/shorts", ["shorts", "youtube"]),
            "library": ("https://www.youtube.com/feed/library", ["library", "youtube"]),
        }},
    "google": {"name": "Google", "home": "https://www.google.com/",
               "hints": ["google"], "sections": {}},
    "github": {
        "name": "GitHub", "home": "https://github.com/", "hints": ["github"],
        "sections": {
            "notifications": ("https://github.com/notifications", ["notifications", "github"]),
            "pulls": ("https://github.com/pulls", ["pull requests", "github"]),
            "issues": ("https://github.com/issues", ["issues", "github"]),
        }},
    "facebook": {
        "name": "Facebook", "home": "https://www.facebook.com/",
        "hints": ["facebook"],
        "sections": {
            "messages": ("https://www.facebook.com/messages/", ["messenger", "facebook"]),
            "notifications": ("https://www.facebook.com/notifications", ["notifications", "facebook"]),
        }},
    "instagram": {
        "name": "Instagram", "home": "https://www.instagram.com/",
        "hints": ["instagram"],
        "sections": {
            "messages": ("https://www.instagram.com/direct/inbox/", ["instagram", "inbox"]),
        }},
    "twitter": {"name": "X", "home": "https://x.com/", "hints": ["x", "twitter"],
                "sections": {"messages": ("https://x.com/messages", ["x", "messages"]),
                             "notifications": ("https://x.com/notifications", ["x", "notifications"])}},
    "whatsapp": {"name": "WhatsApp Web", "home": "https://web.whatsapp.com/",
                 "hints": ["whatsapp"], "sections": {"messages": ("https://web.whatsapp.com/", ["whatsapp"])}},
}

# RC4: many more sites openable by name (any other name falls back to
# domain-guess + search-first-result in the assistant).
for _k,_n,_u in [
 ("cricbuzz","Cricbuzz","https://www.cricbuzz.com/cricket-match/live-scores"),
 ("espncricinfo","ESPNcricinfo","https://www.espncricinfo.com/"),
 ("bing","Bing","https://www.bing.com/"),
 ("amazon","Amazon","https://www.amazon.in/"),("flipkart","Flipkart","https://www.flipkart.com/"),
 ("myntra","Myntra","https://www.myntra.com/"),("meesho","Meesho","https://www.meesho.com/"),
 ("swiggy","Swiggy","https://www.swiggy.com/"),("zomato","Zomato","https://www.zomato.com/"),
 ("irctc","IRCTC","https://www.irctc.co.in/"),("makemytrip","MakeMyTrip","https://www.makemytrip.com/"),
 ("chatgpt","ChatGPT","https://chatgpt.com/"),("claude","Claude","https://claude.ai/"),
 ("gemini","Gemini","https://gemini.google.com/"),("perplexity","Perplexity","https://www.perplexity.ai/"),
 ("deepseek","DeepSeek","https://chat.deepseek.com/"),("copilot","Copilot","https://copilot.microsoft.com/"),
 ("grok","Grok","https://grok.com/"),("aistudio","Google AI Studio","https://aistudio.google.com/"),
 ("stackoverflow","Stack Overflow","https://stackoverflow.com/"),
 ("leetcode","LeetCode","https://leetcode.com/"),("geeksforgeeks","GeeksforGeeks","https://www.geeksforgeeks.org/"),
 ("wikipedia","Wikipedia","https://en.wikipedia.org/"),("spotifyweb","Spotify","https://open.spotify.com/"),
 ("hotstar","Hotstar","https://www.hotstar.com/"),("netflix","Netflix","https://www.netflix.com/"),
 ("primevideo","Prime Video","https://www.primevideo.com/"),("telegram","Telegram","https://web.telegram.org/"),
 ("discord","Discord","https://discord.com/app"),("reddit","Reddit","https://www.reddit.com/"),
 ("quora","Quora","https://www.quora.com/"),("pinterest","Pinterest","https://www.pinterest.com/"),
 ("snapchat","Snapchat","https://www.snapchat.com/"),("twitch","Twitch","https://www.twitch.tv/"),
 ("news","Google News","https://news.google.com/"),("maps","Google Maps","https://maps.google.com/"),
 ("drive","Google Drive","https://drive.google.com/"),("docs","Google Docs","https://docs.google.com/"),
 ("sheets","Google Sheets","https://sheets.google.com/"),("calendar","Google Calendar","https://calendar.google.com/"),
 ("meet","Google Meet","https://meet.google.com/"),("photos","Google Photos","https://photos.google.com/"),
 ("paytm","Paytm","https://paytm.com/"),("phonepe","PhonePe","https://www.phonepe.com/"),
 ("fiverr","Fiverr","https://www.fiverr.com/"),("naukri","Naukri","https://www.naukri.com/"),
 ("indeed","Indeed","https://www.indeed.com/"),("coursera","Coursera","https://www.coursera.org/"),
 ("udemy","Udemy","https://www.udemy.com/"),("khanacademy","Khan Academy","https://www.khanacademy.org/"),
]:
    SITES.setdefault(_k, {"name":_n,"home":_u,"hints":[_k,_n.lower()],"sections":{}})
SITES["cricbuzz"]["sections"]={"india matches":("https://www.cricbuzz.com/cricket-team/india/2/matches",["india","cricbuzz"]),
 "live scores":("https://www.cricbuzz.com/cricket-match/live-scores",["cricbuzz"])}

SECTION_ALIASES = {"inbox": "messages", "chats": "messages", "chat": "messages",
                   "pull": "pulls"}

KNOWLEDGE = {  # offline fallback when no AI key / no network
    "java": "Java is a general-purpose, object-oriented programming language "
            "created by Sun Microsystems in 1995. Programs compile to bytecode "
            "that runs on the Java Virtual Machine, so the same code runs on "
            "Windows, macOS and Linux. It is widely used for Android apps, "
            "enterprise back ends and large-scale systems.",
    "python": "Python is a high-level, readable programming language used for "
              "automation, data science, web back ends and AI. Its simple "
              "syntax makes it a popular first language.",
    "chrome": "Google Chrome is a free web browser from Google, known for its "
              "speed, tab-based interface and large extension library.",
    "linkedin": "LinkedIn is a professional networking site used for building "
                "a career profile, connecting with colleagues, finding jobs "
                "and messaging recruiters.",
    "youtube": "YouTube is Google's video-sharing platform where people watch, "
               "upload and comment on videos, including music and tutorials.",
    "ai": "Artificial intelligence (AI) is software that performs tasks "
          "normally needing human intelligence, such as understanding "
          "language, recognising images and making decisions.",
    "html": "HTML (HyperText Markup Language) is the standard markup language "
            "that defines the structure of web pages.",
    "javascript": "JavaScript is the programming language of the web. It runs "
                  "in browsers to make pages interactive, and on servers via Node.js.",
}
