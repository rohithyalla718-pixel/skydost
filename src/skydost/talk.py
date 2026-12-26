"""Reply language, safe spoken summaries and interruptible Windows speech.

RC25: strictly Telugu + Tenglish + English; natural Google-Assistant-style
responses matching the user's language."""
import tempfile, os, re, sys, threading, queue, subprocess, json, time

TE = r'[\u0c00-\u0c7f]'
ROM = r'\b(?:mowa|mava|okati|rendu|moodu|avunu|ledu|sare|unnava|unnavu|bagunnava|chestunnav|chesthunnav|ekkada|epudu|eppudu|emiti|emaina|emundi|cheppandi|cheppu|telugulo|cheptava|matladatava|matladu|naatho|neetho|chey+y?i?|cheyyandi|chesi|chesey|pettu|pampu|enti|ante|ela|enduku|ivvu|kavali|penchu|taggu|tagginchu|theruvu|teruvu|moosey|moosi|vellu|naku|naaku|inka|chesuko|avuthundi|cheppava|chupinchu|chudu|paina|paiki|kinda|cheyaku|vaddu|evaru|gurinchi|andulo|ippudu|vethuku|pettandi)\b'
FOLLOW = r'^(?:and why|why|tell me more|explain (?:it|that|more)|give (?:me )?an example|simpler|more details|what about|inka|example (?:ivvu|cheppu)|simple ga|enduku|ఇంకా|ఉదాహరణ|ఎందుకు|దాని గురించి)\b'


def language(text):
    if re.search(TE, text):
        return 'mix' if re.search(r'\b(?:open|close|play|search|explain|click|message|send|simple|example)\b', text, re.I) else 'te'
    return 'mix' if re.search(ROM, text, re.I) else 'en'


def follow(text):
    return bool(re.search(FOLLOW, text.strip(), re.I))


def explanation(text):
    return bool(re.search(r"(?i)^(how (do i|can i|should i|to)|what (is|are|does)|why (is|does|do)|explain (how|why))\b|\bela (?:cheyali|cheyyali|cheyyaali|chesukovali)\b|ఎలా చేయాలి", text.strip()))


def sensitive(text):
    from .privacy import is_sensitive_text
    return is_sensitive_text(text) or bool(re.search(r'[\w.-]+@[\w.-]+|\d{6,}', text or ''))


def phrase(d, outcome=None):
    lang = d.get('lang', 'en')
    def choose(en, te, mix=None):
        return en if lang == 'en' else (mix if lang == 'mix' and mix else te)
    if outcome == 'question':
        if d.get('await_message'):
            return choose("Chat is open. What message should I send?",
                          "చాట్ ఓపెన్ అయింది. ఏ మెసేజ్ పంపాలో చెప్పండి.",
                          "చాట్ ఓపెన్ చేసాను. ఏ మెసేజ్ పంపాలో చెప్పండి.")
        if d.get('choices'):
            return choose(f"Which one? Say a number from one to {d['choices']}.",
                          f"ఏది ఎంచుకోవాలి? ఒకటి నుంచి {d['choices']} వరకు ఒక సంఖ్య చెప్పండి.")
        if d.get('approval'):
            return choose('Please review the details on screen before approving.',
                          'అనుమతి ఇచ్చే ముందు తెరపై వివరాలు చూడండి.',
                          'అప్రూవ్ చేసే ముందు స్క్రీన్ మీద వివరాలు చూడండి.')
        if d.get('cancel'):
            return choose('I did not run anything.', 'నేను ఏమీ చేయలేదు.')
        return choose('Could you clarify? Please check the screen.',
                      'మరోసారి వివరంగా చెప్పగలరా?', 'మరోసారి స్పష్టంగా చెప్పగలరా?')
    if outcome == 'failed':
        return choose('I could not complete that. Please check the details on screen.',
                      'అది పూర్తి చేయలేకపోయాను. వివరాలు తెరపై చూడండి.',
                      'అది పూర్తి కాలేదు. దయచేసి స్క్రీన్ మీద వివరాలు చూడండి.')
    if outcome == 'done':
        if d.get('answer'):
            return d['answer'][:600] if not sensitive(d['answer']) else ''
        if d.get('cancel'):
            return choose('Nothing was run.', 'నేను ఏమీ చేయలేదు.')
        if d.get('opened'):
            name = d.get('target', '')
            if re.fullmatch(r'[\w .-]{1,35}', name) and not sensitive(name):
                return choose(f"{name} is open.", f"{name} తెరుచుకుంది.", f"{name} ఓపెన్ అయింది.")
        return choose('Please check the result on screen.', 'ఫలితం తెరపై చూడండి.', 'ఫలితం స్క్రీన్ మీద చూడండి.')
    kind = d.get('kind')
    if kind in ('open_app', 'open_site'):
        name = d.get('target', '')
        if re.fullmatch(r'[\w .-]{1,35}', name) and not sensitive(name):
            return choose(f"I'm opening {name}.", f'{name} తెరుస్తున్నాను.', f'{name} ఓపెన్ చేస్తున్నాను.')
    if kind == 'open_chat':
        return choose("Opening that chat.", "ఆ చాట్ తెరుస్తున్నాను.", "ఆ చాట్ ఓపెన్ చేస్తున్నాను.")
    if kind == 'play':
        return choose("I'm looking for that to play.", 'అది వినిపించడానికి వెతుకుతున్నాను.', 'ప్లే చేయడానికి వెతుకుతున్నాను.')
    if kind in ('search', 'in_app_search'):
        return choose("I'm searching.", 'వెతుకుతున్నాను.', 'సెర్చ్ చేస్తున్నాను.')
    return ''


_FEMALE_NAMES = ('zira','heera','neerja','shruti','aria','jenny','hazel','susan','linda','sonia','natasha','libby','clara','ava','emma','sara','kalpana','female')
_MALE_NAMES = ('david','mark','george','richard','james','ravi','mohan','prabhat','guy','andrew','brian','male')

def pick_female_sapi_voice(voices):
    """Return the best female SAPI voice item from a collection, preferring Gender=Female."""
    count = getattr(voices, 'Count', 0)
    if not count:
        return None
    best = None
    best_score = -999
    for i in range(count):
        v = voices.Item(i)
        try: desc = str(v.GetDescription() or '').casefold()
        except Exception: desc = ''
        try: gender = str(v.GetAttribute('Gender') or '').casefold()
        except Exception: gender = ''
        score = 0
        if gender == 'female': score += 100
        elif gender == 'male': score -= 100
        if any(nm in desc for nm in _FEMALE_NAMES): score += 40
        if any(nm in desc for nm in _MALE_NAMES) and not any(nm in desc for nm in _FEMALE_NAMES): score -= 40
        if 'india' in desc or 'en-in' in desc or 'te-in' in desc: score += 15
        if score > best_score:
            best, best_score = v, score
    return best if best_score >= 0 else None

def windows_speak(text, lang, online):
    if online:
        try:
            import edge_tts, asyncio, ctypes
            voice_id = 'en-IN-NeerjaNeural' if lang == 'en' else 'te-IN-ShrutiNeural'
            with tempfile.TemporaryDirectory(dir=os.environ.get('SKYDOST_REPLY_TEMP')) as folder:
                path = os.path.join(folder, 'reply.mp3')
                asyncio.run(edge_tts.Communicate(text, voice_id).save(path))
                def mci(cmd):
                    if ctypes.windll.winmm.mciSendStringW(cmd, None, 0, None):
                        raise RuntimeError('Playback')
                mci(f'open "{path}" type mpegvideo alias reply')
                try:
                    mci('play reply wait')
                finally:
                    mci('close reply')
            return
        except Exception:
            pass
    import comtypes.client
    speaker = comtypes.client.CreateObject('SAPI.SpVoice', dynamic=True)
    lang_code = '409' if lang == 'en' else '44A'
    voices = speaker.GetVoices('Language=' + lang_code, '')
    chosen = pick_female_sapi_voice(voices)
    if chosen is None and lang != 'en':
        raise RuntimeError('Missing female Telugu voice')
    if chosen is None and voices.Count:
        try:
            fvoices = speaker.GetVoices('Gender=Female;Language=409', '')
            chosen = fvoices.Item(0) if fvoices.Count else voices.Item(0)
        except Exception:
            chosen = voices.Item(0)
    if chosen is None:
        raise RuntimeError('Missing voice')
    speaker.Voice = chosen
    speaker.Speak(text, 16)


class Speaker:
    def __init__(self, prefs, notice):
        self.prefs, self.notice = prefs, notice
        self.lock = threading.Lock()
        self.generation = 0
        self.proc = None
        self.q = queue.Queue()
        threading.Thread(target=self.worker, daemon=True).start()

    def stop(self):
        with self.lock:
            self.generation += 1
            if self.proc is not None and self.proc.poll() is None:
                try:
                    self.proc.kill()
                except OSError:
                    pass

    def before_mic(self):
        self.stop()
        with self.lock:
            p = self.proc
        if p is not None:
            p.wait(timeout=1)
            time.sleep(.06)

    def say(self, d, outcome=None, test=False):
        if not test and (self.prefs.get('mute_replies') or self.prefs.get('voice_preview')):
            return
        text = phrase(d, outcome)
        again = bool(
            not test
            and (
                (d.get("answer") and outcome == "done")
                or ((d.get("choices") or d.get("await_message")) and outcome == "question")
            )
            and (self.prefs.get("conversation") or d.get("await_message"))
        )
        if text:
            self.q.put((self.generation, text, d.get('lang', 'en'), bool(outcome), again))

    def worker(self):
        while True:
            gen, text, lang, final, again = self.q.get()
            p = None
            folder = None
            try:
                with self.lock:
                    if gen != self.generation:
                        continue
                    online = bool(self.prefs.get('online_replies')) and self.prefs.get('voice_model') != 'Local voice only'
                    folder = tempfile.TemporaryDirectory()
                    p = self.proc = subprocess.Popen(
                        [sys.executable, '-m', 'skydost.talk'],
                        env=dict(os.environ, SKYDOST_REPLY_TEMP=folder.name),
                        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                p.communicate(json.dumps([text, lang, online]).encode(), timeout=45 if final else 6)
                if p.returncode:
                    raise RuntimeError('speech')
                if again and gen == self.generation:
                    time.sleep(.30)
                    if gen == self.generation:
                        self.followup(gen)
            except Exception:
                if p and p.poll() is None:
                    p.kill()
                    try:
                        p.wait(timeout=1)
                    except Exception:
                        pass
                if gen == self.generation and final:
                    self.notice('Speech unavailable. Check Windows voices or enable online replies in Settings.')
            finally:
                with self.lock:
                    self.proc = None
                if folder:
                    try:
                        folder.cleanup()
                    except OSError:
                        pass


if __name__ == '__main__':
    windows_speak(*json.load(sys.stdin))
