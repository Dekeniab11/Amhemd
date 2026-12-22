#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run amazon_now_bot.py as it is, with subscribers in the loop.

amazon_now_bot.py is Mohamed's own file and stays byte-for-byte unchanged.
This runner imports it and wraps two of its functions so that:

  * deal alerts go to the owner chats **and** every subscriber, and
  * round summaries and cookie-renewal warnings go to the owner chats only,
    so a subscriber gets offers and nothing else.

NOW_CHAT_ID carries the full list (owners first, then subscribers) and
NOW_OWNER_CHAT_ID carries just the owners; both are set by tg_subs.py
export-env from the repo Secret plus the private subscriber store.
"""

import json
import os
import sys
import time

import requests

import amazon_now_bot as bot

# amazon_now_bot.py is Mohamed's file and is not edited. It sends through
# requests.post and never says what Telegram answered when a send fails, so the
# failure is invisible in the log and the same product just fails again next
# round. Wrap requests.post for the length of this process and print Telegram's
# status code and the head of its reply. Nothing else about the send changes.
_orig_post = requests.post


_SENT_THIS_RUN = [0]
_CURRENT_OFFER_RESULTS = [None]
_RECEIPTS_PATH = os.environ.get("RADAR_TELEGRAM_RECEIPTS", "telegram_receipts.json")
_RECEIPTS = {"channel_offers_accepted": 0, "owner_offers_accepted": 0,
             "other_offers_accepted": 0, "telegram_errors": 0}


def _save_receipts():
    try:
        tmp = _RECEIPTS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(_RECEIPTS, fh)
        os.replace(tmp, _RECEIPTS_PATH)
    except Exception as e:
        print("telegram receipt write failed:", type(e).__name__)


def _post_logging_telegram(url=None, *args, **kwargs):
    resp = _orig_post(url, *args, **kwargs)
    if "api.telegram.org" in str(url):
        payload = kwargs.get("json") or {}
        cid = str(payload.get("chat_id") or "")
        try:
            ok = resp.status_code == 200 and bool((resp.json() or {}).get("ok"))
        except Exception:
            ok = False
        if not ok:
            _RECEIPTS["telegram_errors"] += 1
            # Telegram's own words, minus anything that could carry a secret:
            # the method, the status and the first 120 characters of its reply.
            try:
                detail = str((resp.json() or {}).get("description") or "")[:120]
            except Exception:
                detail = ""
            method = str(url).rsplit("/", 1)[-1]
            print("TG ERROR %s status=%s desc=%s" % (method, resp.status_code, detail))
        if _CURRENT_OFFER_RESULTS[0] is not None and cid:
            _CURRENT_OFFER_RESULTS[0][cid] = _CURRENT_OFFER_RESULTS[0].get(cid, False) or ok
        if ok and "sendPhoto" in str(url):
            _SENT_THIS_RUN[0] += 1
    return resp


requests.post = _post_logging_telegram


# The delivery area label. check_area() in amazon_now_bot.py knows Alexandria
# keywords and one Cairo/Giza bucket, so a session saved on a city it does not
# name reads as OTHER. His file stays untouched, so the relabel happens here,
# and only for a workflow that asks for it: NOW_AREA_LABEL_IF_OTHER stands in
# for OTHER, and NOW_AREA_LABEL_IF_GIZA stands in for a header that names Giza.
# ALEXANDRIA is never relabelled - that reading means the wrong cookie was
# supplied and it has to stay loud.
_AREA_LABEL_IF_OTHER = (os.environ.get("NOW_AREA_LABEL_IF_OTHER") or "").strip()

# Giza needs more than a relabel. check_area() puts a Giza header in the same
# CAIRO_OR_GIZA bucket as a Cairo one, so the bucket alone cannot tell the two
# apart, and a Cairo jar would then scan Cairo and print Giza. With
# NOW_AREA_REQUIRE_GIZA=1 the header text is read directly: it has to name Giza
# and must not name Cairo, and only then is the area relabelled.
_REQUIRE_GIZA = (os.environ.get("NOW_AREA_REQUIRE_GIZA") or "").strip()
_AREA_LABEL_IF_GIZA = (os.environ.get("NOW_AREA_LABEL_IF_GIZA") or "").strip()

_ALEX_KEYS = (
    "alexandria", "alex", "\u0627\u0644\u0625\u0633\u0643\u0646\u062f\u0631\u064a\u0629", "\u0627\u0644\u0627\u0633\u0643\u0646\u062f\u0631\u064a\u0629",
    "\u0627\u0633\u0643\u0646\u062f\u0631\u064a\u0629", "\u0628\u0627\u0628 \u0634\u0631\u0642\u064a", "\u0627\u0644\u0639\u0637\u0627\u0631\u064a\u0646",
    "\u0627\u0644\u0645\u0646\u0634\u064a\u0629", "\u0645\u062d\u0631\u0645 \u0628\u0643", "\u0643\u0631\u0645\u0648\u0632", "\u063a\u064a\u0637 \u0627\u0644\u0639\u0646\u0628",
    "\u0627\u0644\u0648\u0631\u062f\u064a\u0627\u0646", "\u0627\u0644\u0645\u0643\u0633", "\u0627\u0644\u062f\u062e\u064a\u0644\u0629", "\u0627\u0644\u0639\u062c\u0645\u064a",
    "\u0627\u0644\u0628\u064a\u0637\u0627\u0634", "\u0627\u0644\u0647\u0627\u0646\u0648\u0641\u064a\u0644", "\u0627\u0644\u0639\u0627\u0645\u0631\u064a\u0629",
    "\u0628\u0631\u062c \u0627\u0644\u0639\u0631\u0628", "\u0623\u0628\u0648 \u0642\u064a\u0631", "\u0627\u0628\u0648 \u0642\u064a\u0631", "\u0627\u0644\u0645\u0639\u0645\u0648\u0631\u0629",
    "\u0627\u0644\u0645\u0646\u062a\u0632\u0647", "\u0633\u064a\u062f\u064a \u0628\u0634\u0631", "\u0627\u0644\u0639\u0635\u0627\u0641\u0631\u0629",
    "\u0627\u0644\u0645\u0646\u062f\u0631\u0629", "\u0641\u064a\u0643\u062a\u0648\u0631\u064a\u0627", "\u0633\u0627\u0646 \u0633\u062a\u064a\u0641\u0627\u0646\u0648",
    "\u0633\u0627\u0628\u0627 \u0628\u0627\u0634\u0627", "\u0633\u0628\u0648\u0631\u062a\u0646\u062c", "\u0627\u0644\u0634\u0627\u0637\u0628\u064a",
    "\u0627\u0644\u0623\u0632\u0627\u0631\u064a\u0637\u0629", "\u0627\u0644\u0627\u0632\u0627\u0631\u064a\u0637\u0629", "\u0643\u0627\u0645\u0628 \u0634\u064a\u0632\u0627\u0631",
    "\u0633\u0645\u0648\u062d\u0629", "\u0633\u0645\u0648\u062d\u0647", "\u0633\u064a\u062f\u064a \u062c\u0627\u0628\u0631", "\u0645\u0635\u0637\u0641\u0649 \u0643\u0627\u0645\u0644",
    "\u0643\u0644\u064a\u0648\u0628\u0627\u062a\u0631\u0627", "\u0631\u0634\u062f\u064a", "\u0628\u0627\u0643\u0648\u0633", "\u0627\u0644\u0639\u0648\u0627\u064a\u062f",
    "\u0627\u0644\u0633\u064a\u0648\u0641", "\u0627\u0644\u0631\u0645\u0644", "\u062c\u0646\u0627\u0643\u0644\u064a\u0633", "\u0628\u0648\u0644\u0643\u0644\u064a",
    "\u0632\u064a\u0632\u064a\u0646\u064a\u0627", "\u0643\u0641\u0631 \u0639\u0628\u062f\u0647", "\u062c\u0644\u064a\u0645",
    "\u0627\u0644\u0625\u0628\u0631\u0627\u0647\u064a\u0645\u064a\u0629", "\u0627\u0644\u0627\u0628\u0631\u0627\u0647\u064a\u0645\u064a\u0629",
    "\u0645\u062d\u0637\u0629 \u0627\u0644\u0631\u0645\u0644", "\u0627\u0644\u0623\u0646\u0641\u0648\u0634\u064a", "\u0627\u0644\u0627\u0646\u0641\u0648\u0634\u064a",
    "\u0627\u0644\u0642\u0628\u0627\u0631\u064a", "\u0627\u0644\u0645\u0638\u0644\u0648\u0645", "\u0627\u0644\u0637\u0627\u0628\u064a\u0629",
)

_GIZA_KEYS = (
    "giza", "الجيزة", "جيزة", "الدقي", "dokki", "المهندسين", "mohandessin",
    "الهرم", "haram", "فيصل", "faisal", "اكتوبر", "أكتوبر", "october",
    "الشيخ زايد", "sheikh zayed", "حدائق الاهرام", "حدائق الأهرام", "العجوزة",
    "agouza", "إمبابة", "امبابة", "imbaba", "بولاق", "boulaq", "منيب", "moneeb",
)
# Words that mean the session is on Cairo, not Giza. "مصر" alone is left out on
# purpose: it appears in too much page furniture to be a safe signal.
_CAIRO_KEYS = (
    "cairo", "القاهرة", "مدينة نصر", "nasr city", "المعادي", "maadi",
    "مصر الجديدة", "heliopolis", "التجمع", "new cairo", "شبرا", "shubra",
    "الزمالك", "zamalek", "وسط البلد", "downtown", "مصر القديمة",
)


_LOC_LINK_SELS = ["#nav-global-location-popover-link", "#glow-ingress-block",
                  "[data-csa-c-content-id*=location]", "#nav-global-location-slot a",
                  "a[data-csa-c-content-id*=location]"]
_LOC_INPUT_SELS = ["#GLUXZipUpdateInput", "input[id*=zip]", "input[type=text][name*=zip]",
                   "input[type=search]", "input[type=text]"]
_LOC_APPLY_SELS = ["#GLUXZipUpdate", "input[name=GLUXZipUpdate]", "button[name=glowDoneButton]",
                   "#GLUXSubmit", "button:has-text('\u062a\u0637\u0628\u064a\u0642')",
                   "button:has-text('Apply')", "button:has-text('Done')"]

_AREA_TEXT = {
    "ALEXANDRIA": ("\u0627\u0644\u0625\u0633\u0643\u0646\u062f\u0631\u064a\u0629",
                   ("alexandria", "\u0627\u0644\u0625\u0633\u0643\u0646\u062f\u0631\u064a\u0629",
                    "\u0627\u0644\u0627\u0633\u0643\u0646\u062f\u0631\u064a\u0629",
                    "\u0627\u0633\u0643\u0646\u062f\u0631\u064a\u0629",
                    "\u0625\u0633\u0643\u0646\u062f\u0631\u064a\u0629", "alex")),
    "CAIRO_OR_GIZA": ("\u0627\u0644\u0642\u0627\u0647\u0631\u0629",
                      ("cairo", "\u0627\u0644\u0642\u0627\u0647\u0631\u0629", "giza",
                       "\u0627\u0644\u062c\u064a\u0632\u0629")),
}


def _probe(msg):
    """Keep a short trace of what the location step did, for the service logs."""
    try:
        os.makedirs("addr3", exist_ok=True)
        with open(os.path.join("addr3", "probe.txt"), "a", encoding="utf-8") as fh:
            fh.write("%s %s %s\n" % (_RUN_ID, getattr(bot, "SCAN_GROUP", ""), msg))
    except Exception:
        pass


def _header_matches(page, keys):
    txt = _area_header_text(page).lower()
    return any(k in txt for k in keys)


def ensure_area(page, want_label, keys, attempts=1):
    """Set the delivery area through Amazon's own location picker.

    The cookie jar decides which session we get, but the delivery address is
    kept by Amazon server-side, so a guest session falls back to a default city.
    This drives the picker and then lets the caller re-read the header; it never
    decides by itself that the area is right.
    """
    if _header_matches(page, keys):
        return True
    _probe("picker: start")
    print("AREA SET: header does not name the area yet, opening the picker")
    for _ in range(attempts):
        opened = False
        for sel in _LOC_LINK_SELS:
            try:
                el = page.query_selector(sel)
                if el and el.is_visible():
                    el.click()
                    opened = True
                    break
            except Exception:
                continue
        if not opened:
            _probe("picker: link-not-found")
            print("AREA SET: location picker link not found")
            return False
        page.wait_for_timeout(1500)
        typed = False
        for sel in _LOC_INPUT_SELS:
            try:
                el = page.query_selector(sel)
                if el and el.is_visible():
                    el.click()
                    el.fill(want_label)
                    typed = True
                    break
            except Exception:
                continue
        if not typed:
            _probe("picker: no-text-field")
            print("AREA SET: picker has no text field")
            return False
        page.wait_for_timeout(2000)
        picked = False
        for sel in ("[role=option]", "li[role=option]", ".suggestion-item",
                    "#GLUXSuggestionList li", "ul li[data-value]"):
            try:
                for it in page.query_selector_all(sel):
                    txt = (it.inner_text() or "").lower()
                    if any(k in txt for k in keys):
                        it.click()
                        picked = True
                        break
            except Exception:
                continue
            if picked:
                break
        if not picked:
            _probe("picker: no-suggestion")
            print("AREA SET: no suggestion matched the area name")
        page.wait_for_timeout(800)
        for sel in _LOC_APPLY_SELS:
            try:
                el = page.query_selector(sel)
                if el and el.is_visible():
                    el.click()
                    break
            except Exception:
                continue
        page.wait_for_timeout(2500)
        if _header_matches(page, keys):
            _probe("picker: header-matches")
            print("AREA SET: header now names the area")
            return True
    _probe("picker: header-unchanged")
    print("AREA SET: picker did not change the header")
    return False


def _area_header_text(page):
    """The delivery-location text the bot's own check_area() reads, verbatim."""
    try:
        return (page.evaluate(
            "() => { const s = ['#glow-ingress-block','#nav-global-location-slot','#nav-global-location-popover-link','[id*=glow-ingress]','[data-csa-c-content-id*=location]']; "
            "for (const q of s) { const e = document.querySelector(q); if (e && e.innerText && e.innerText.trim()) return e.innerText.trim(); } return ''; }"
        ) or "")
    except Exception:
        return ""

# The other half of that. A session saved while the site was set to another
# city reads as that city, not as OTHER, and the round would then scan and send
# another city's offers under this city's name. NOW_REQUIRE_BUCKET names the one
# reading this workflow may run in; anything else aborts the round before a
# single offer goes out, and tells the owners once instead of every half hour.
_REQUIRE_BUCKET = (os.environ.get("NOW_REQUIRE_BUCKET") or "").strip().upper()
_RUN_ID = (os.environ.get("RADAR_JOB_ID") or "").strip()


def _abort_wrong_area(bucket, header_text=""):
    try:
        os.makedirs("addr3", exist_ok=True)
        with open(os.path.join("addr3", "abort_area.txt"), "w", encoding="utf-8") as fh:
            fh.write("%s %s %s header_len=%d giza_kw=%r cairo_kw=%r\n" % (
                _RUN_ID, getattr(bot, "SCAN_GROUP", ""), bucket, len(header_text or ""),
                any(k in (header_text or "").lower() for k in _GIZA_KEYS),
                any(k in (header_text or "").lower() for k in _CAIRO_KEYS)))
    except Exception as e:
        print("could not write the area marker:", e)
    token = (os.environ.get("NOW_TELEGRAM_TOKEN") or "").strip()
    owners = (os.environ.get("NOW_OWNER_CHAT_ID") or bot.CHAT_ID or "").strip()
    want = (_AREA_LABEL_IF_OTHER or _AREA_LABEL_IF_GIZA
            or ("الإسكندرية" if _REQUIRE_BUCKET == "ALEXANDRIA" else "الجيزة"))
    text = ("⚠️ Amazon Now (%s):\n"
            "• الكوكيز محفوظة على عنوان مختلف (%s).\n"
            "• الجولة لم تُشغّل، فلم تُرسل عروض مدينة أخرى باسم %s.\n"
            "• احفظ الكوكيز من جديد والعنوان متظبط على %s.") % (want, bucket, want, want)
    for cid in [c.strip() for c in owners.split(",") if c.strip()]:
        try:
            requests.post("https://api.telegram.org/bot%s/sendMessage" % token,
                          json={"chat_id": cid, "text": text}, timeout=20)
        except Exception as e:
            print("area warning send failed:", e)
    print("ABORT: delivery area is %r, expected %r - round not run" % (bucket, _REQUIRE_BUCKET))
    if header_text:
        print("ABORT: header_len=%d giza=%r cairo=%r"
              % (len(header_text),
                 any(k in header_text for k in _GIZA_KEYS),
                 any(k in header_text for k in _CAIRO_KEYS)))
    sys.stdout.flush()
    os._exit(3)


if _AREA_LABEL_IF_OTHER or _REQUIRE_BUCKET or _REQUIRE_GIZA:
    _orig_check_area = bot.check_area

    def _check_area_guarded(page):
        _orig_check_area(page)
        try:
            bucket = ((getattr(bot, "AREA_INFO", {}) or {}).get("bucket") or "")
        except Exception:
            bucket = ""
        if _REQUIRE_BUCKET and bucket != _REQUIRE_BUCKET:
            label, keys = _AREA_TEXT.get(_REQUIRE_BUCKET, ("", ()))
            if keys and ensure_area(page, label, keys):
                try:
                    _orig_check_area(page)
                except Exception:
                    pass
                bucket = ((getattr(bot, "AREA_INFO", {}) or {}).get("bucket") or "")
        if _REQUIRE_BUCKET == "ALEXANDRIA" and bucket != "ALEXANDRIA":
            # His bot only knows the word Alexandria. Amazon often prints the
            # district instead ("Deliver to ... - \u0642\u0633\u0645 \u0628\u0627\u0628 \u0634\u0631\u0642\u064a"), which is still
            # Alexandria. A header naming a Cairo or Giza place never passes.
            txt = _area_header_text(page).lower()
            alex_hit = any(k in txt for k in _ALEX_KEYS)
            other_hit = any(k in txt for k in _GIZA_KEYS) or any(k in txt for k in _CAIRO_KEYS)
            if alex_hit and not other_hit:
                bot.AREA_INFO = {"bucket": _AREA_LABEL_IF_OTHER or "\u0627\u0644\u0625\u0633\u0643\u0646\u062f\u0631\u064a\u0629"}
                print("AREA LABEL: %s -> %s (Alexandria district in the header)" % (bucket, bot.AREA_INFO["bucket"]))
                bucket = "ALEXANDRIA"
        if _REQUIRE_BUCKET and bucket != _REQUIRE_BUCKET:
            _abort_wrong_area(bucket, _area_header_text(page))
        if _REQUIRE_GIZA:
            txt = _area_header_text(page).lower()
            if not any(k in txt for k in _GIZA_KEYS) or any(k in txt for k in _CAIRO_KEYS):
                _abort_wrong_area(bucket, txt)
            bot.AREA_INFO = {"bucket": _AREA_LABEL_IF_GIZA or "الجيزة"}
            print("AREA LABEL: %s -> %s" % (bucket, bot.AREA_INFO["bucket"]))
        if _AREA_LABEL_IF_OTHER and bucket == "OTHER":
            bot.AREA_INFO = {"bucket": _AREA_LABEL_IF_OTHER}
            print("AREA LABEL: OTHER ->", _AREA_LABEL_IF_OTHER)

    _check_area_guarded.__name__ = "check_area"
    bot.check_area = _check_area_guarded


def _owners_only(fn):
    owners = (os.environ.get("NOW_OWNER_CHAT_ID") or "").strip()
    if not owners:
        return fn

    def wrapper(*args, **kwargs):
        everyone = bot.CHAT_ID
        bot.CHAT_ID = owners  # the wrapped function reads this global itself
        try:
            return fn(*args, **kwargs)
        finally:
            bot.CHAT_ID = everyone

    wrapper.__name__ = getattr(fn, "__name__", "wrapped")
    return wrapper


bot.send_round_summary = _owners_only(bot.send_round_summary)
bot.maybe_send_cookie_alert = _owners_only(bot.maybe_send_cookie_alert)


# Products he asked to stop seeing in Amazon Now alerts. The skip sits at the send itself so every area (Alexandria, Cairo, Giza) obeys it, and a skipped product is not counted as sent and not written to the state file: delete its ASIN here and a later round can send it again.
NO_SEND_ASINS = {"B07YP1DG5T", "B0BVBQN7WN", "B08WJNQFVH", "B009EPA61A"}

_orig_send_telegram_deal = bot.send_telegram_deal


def _send_telegram_deal_skipping_no_send(caption, img_url="", buttons=None):
    blob = (str(caption or "") + " " + json.dumps(buttons or [], ensure_ascii=False)).upper()
    for asin in NO_SEND_ASINS:
        if asin.upper() in blob:
            print("SKIP: %s is on the no-send list, offer not sent" % asin)
            return False
    results = {}
    _CURRENT_OFFER_RESULTS[0] = results
    try:
        accepted = _orig_send_telegram_deal(caption, img_url=img_url, buttons=buttons)
    finally:
        _CURRENT_OFFER_RESULTS[0] = None
    if accepted:
        owners = {x.strip() for x in os.environ.get("NOW_OWNER_CHAT_ID", "").split(",") if x.strip()}
        channel = os.environ.get("NOW_CHANNEL_CHAT_ID", "").strip()
        for cid, ok in results.items():
            if not ok:
                continue
            if cid == channel:
                _RECEIPTS["channel_offers_accepted"] += 1
            elif cid in owners:
                _RECEIPTS["owner_offers_accepted"] += 1
            else:
                _RECEIPTS["other_offers_accepted"] += 1
        _save_receipts()
    return accepted


bot.send_telegram_deal = _send_telegram_deal_skipping_no_send


# The round's record must survive a round that is killed. amazon_now_bot.py
# writes its state file only at the end of a round, so a job timeout or a
# cancellation loses every offer it already sent and the next round sends them
# again. His file stays untouched: record_deal_keys() is the point where a send
# has just been accepted, so wrap it, save the state right there, and let the
# background checkpointer push it to origin every couple of minutes.
from storage import get_store

_STORE = get_store()
_NAMESPACE = (os.environ.get("RADAR_STATE_NAMESPACE") or
             "amazon:" + str(bot.SCAN_GROUP)).strip()
_orig_load_sent = bot.load_and_clean_sent
_orig_save_sent = bot.save_sent


def _load_sent_from_store():
    # Legacy per-run files are migration fallback; central state wins on key collisions.
    saved = _orig_load_sent()
    saved.update(_STORE.get_namespace(_NAMESPACE))
    return saved


def _save_sent_to_store(data):
    _orig_save_sent(data)
    _STORE.replace_namespace(_NAMESPACE, data)


bot.load_and_clean_sent = _load_sent_from_store
bot.save_sent = _save_sent_to_store

# The group scan runs as a subprocess, one browser at a time. The original
# wrapper writes state after every accepted send; its old remote Git checkpoint
# is intentionally removed. The selected backend is storage.py.
class _LocalCheckpoint:
    def start(self):
        return self

    def touch(self):
        return None

    def flush(self):
        return True

    def stop(self):
        return None


CKPT = _LocalCheckpoint()

_orig_record_deal_keys = bot.record_deal_keys


def _record_deal_keys_and_save(sent_deals, *args, **kwargs):
    _orig_record_deal_keys(sent_deals, *args, **kwargs)
    try:
        bot.save_sent(sent_deals)
    except Exception as e:
        print("state save after send failed:", e)


bot.record_deal_keys = _record_deal_keys_and_save


# A round's numbers must belong to that round. The bot writes __LAST_STATS__ at
# the end of a round; when it does not reach that line, the state file keeps the
# PREVIOUS round's block and the summary prints it as this round's result. So
# every stats write is tagged with the run, and at exit the runner fills in its
# own counts if the tag is missing.
_orig_save_stats = bot.save_stats


def _save_stats_tagged(stats_dict, sent_deals=None, *args, **kwargs):
    try:
        if isinstance(stats_dict, dict):
            stats_dict["run_id"] = _RUN_ID
            stats_dict["stats_written_at"] = int(time.time())
            stats_dict["stats_source"] = "bot"
    except Exception:
        pass
    return _orig_save_stats(stats_dict, sent_deals, *args, **kwargs)


bot.save_stats = _save_stats_tagged


def _ensure_round_stats():
    try:
        with open(bot.STATE_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception as e:
        print("stats: state file unreadable at exit:", e)
        return
    if not isinstance(data, dict):
        return
    st = data.get("__LAST_STATS__") or {}
    if str(st.get("run_id") or "") == _RUN_ID:
        return
    data["__LAST_STATS__"] = {
        "run_id": _RUN_ID,
        "stats_source": "runner",
        "group": getattr(bot, "SCAN_GROUP", ""),
        "area": ((getattr(bot, "AREA_INFO", {}) or {}).get("bucket") or "NOT_CHECKED"),
        "sent": _SENT_THIS_RUN[0],
        "items": None,
        "max_disc": None,
        "session_healthy": True,
        "note": "the bot did not write its own round stats; these are the runner's own counts",
    }
    tmp = bot.STATE_FILE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, bot.STATE_FILE)
        print("stats: bot wrote none this round, runner wrote its own counts (sent=%d)" % _SENT_THIS_RUN[0])
    except Exception as e:
        print("stats: could not write the runner's own counts:", e)


if __name__ == "__main__":
    if os.environ.get("NOW_SUPPRESS_GROUP_SUMMARY") == "1":
        bot.send_round_summary = lambda *args, **kwargs: None
    try:
        bot.main()
    finally:
        _ensure_round_stats()
    sys.exit(0)
