#!/usr/bin/env python3
"""Lecture seule de l'etat de charge d'une Mercedes (plugin Jeedom mercedesbat).

Authentification et format des donnees repris de l'integration Home Assistant
mbapi2020 (Rene Nulsch, licence MIT) : https://github.com/ReneNulschDE/mbapi2020

Usage :
  MB_EMAIL=... MB_PASSWORD=... mercedes.py login  <dossier_data>
  mercedes.py status <dossier_data>
Sortie : un objet JSON sur stdout.
"""

import base64
import hashlib
import json
import os
import secrets
import sys
import time
import urllib.parse
import uuid

import requests
from google.protobuf.json_format import MessageToDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mbproto import vehicle_events_pb2  # noqa: E402
from mbproto import client_pb2  # noqa: E402

LOGIN_BASE = "https://id.mercedes-benz.com"
REST_BASE = "https://bff.emea-prod.mobilesdk.mercedes-benz.com"
WIDGET_BASE = "https://widget.emea-prod.mobilesdk.mercedes-benz.com"
CLIENT_ID = "62778dc4-1de3-44f4-af95-115f06a3a008"
REDIRECT_URI = "rismycar://login-callback"
SCOPE = "email profile ciam-uid phone openid offline_access"
APP_NAME = "mycar-store-ece"
APP_VERSION = "1.73.0"
SDK_VERSION = "4.20.1"
OS_NAME = "ios"
OS_VERSION = "26.3"
APP_UA = "Mercedes-Benz/3044 CFNetwork/3860.400.22 Darwin/25.3.0"
SAFARI_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 15_8_3 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/15.6.6 Mobile/15E148 Safari/604.1")
TIMEOUT = 30


class AuthRequired(Exception):
    pass


def out(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False))
    sys.exit(code)


def token_path(data_dir):
    return os.path.join(data_dir, "token.json")


def load_state(data_dir):
    try:
        with open(token_path(data_dir), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(data_dir, state):
    os.makedirs(data_dir, exist_ok=True)
    p = token_path(data_dir)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def oauth_headers(session_id):
    return {
        "Ris-Os-Name": OS_NAME,
        "Ris-Os-Version": OS_VERSION,
        "Ris-Sdk-Version": SDK_VERSION,
        "Ris-Application-Version": APP_VERSION,
        "X-Applicationname": APP_NAME,
        "X-Locale": "en-GB",
        "X-Trackingid": str(uuid.uuid4()),
        "X-Sessionid": session_id,
        "User-Agent": APP_UA,
        "Accept-Language": "en-GB",
    }


def safari_headers(referer=True):
    h = {
        "accept": "application/json, text/plain, */*",
        "content-type": "application/json",
        "origin": LOGIN_BASE,
        "accept-language": "fr-FR,fr;q=0.9",
        "user-agent": SAFARI_UA,
    }
    if referer:
        h["referer"] = LOGIN_BASE + "/ciam/auth/login"
    return h


def login(data_dir, email, password):
    state = load_state(data_dir)
    device_guid = state.get("device_guid") or str(uuid.uuid4())
    s = requests.Session()
    s.cookies.set("CIAM.DEVICE", device_guid)

    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")

    r = s.get(LOGIN_BASE + "/as/authorization.oauth2", params={
        "client_id": CLIENT_ID, "code_challenge": challenge, "code_challenge_method": "S256",
        "redirect_uri": REDIRECT_URI, "response_type": "code", "scope": SCOPE,
    }, headers={"user-agent": SAFARI_UA, "accept": "text/html,*/*;q=0.8"}, timeout=TIMEOUT)
    resume = urllib.parse.parse_qs(urllib.parse.urlparse(r.url).query).get("resume", [None])[0]
    if not resume:
        raise RuntimeError("Etape autorisation : parametre resume absent (HTTP %s)" % r.status_code)

    s.post(LOGIN_BASE + "/ciam/auth/ua", json={"browserName": "Mobile Safari", "browserVersion": "15.6.6",
                                                "osName": "iOS"}, headers=safari_headers(False), timeout=TIMEOUT)

    r = s.post(LOGIN_BASE + "/ciam/auth/login/user", json={"username": email},
               headers=safari_headers(), timeout=TIMEOUT)
    if r.status_code >= 400:
        raise AuthRequired("Adresse e-mail refusee par Mercedes (HTTP %s)" % r.status_code)

    rid = secrets.token_urlsafe(24)
    body = {"username": email, "password": password, "rememberMe": False, "rid": rid}
    r = s.post(LOGIN_BASE + "/ciam/auth/login/pass", json=body, headers=safari_headers(), timeout=TIMEOUT)
    if r.status_code >= 400:
        raise AuthRequired("Mot de passe refuse par Mercedes (HTTP %s)" % r.status_code)
    pre = r.json()

    if pre.get("passkeyDemoEnabled"):
        body["disablePasskeyDemo"] = True
        pre = s.post(LOGIN_BASE + "/ciam/auth/disablePasskeyDemo", json=body,
                     headers=safari_headers(), timeout=TIMEOUT).json()

    result = pre.get("result", "")
    if result == "GOTO_LOGIN_OTP":
        raise AuthRequired("Ce compte Mercedes a la double authentification : non supportee")
    if result == "GOTO_LOGIN_LEGAL_TEXTS":
        pre = s.post(LOGIN_BASE + "/ciam/auth/toas/saveLoginConsent", json={
            "texts": {}, "homeCountry": pre.get("homeCountry", ""),
            "consentCountry": pre.get("consentCountry", "")}, headers=safari_headers(), timeout=TIMEOUT).json()
        result = pre.get("result", "")
    if result != "RESUME2OIDCP":
        raise AuthRequired("Reponse de connexion inattendue : %s" % result)

    h = safari_headers()
    h["accept"] = "text/html,*/*;q=0.8"
    h["content-type"] = "application/x-www-form-urlencoded"
    r = s.post(LOGIN_BASE + resume, data={"token": pre["token"]}, headers=h,
               allow_redirects=False, timeout=TIMEOUT)
    loc = r.headers.get("location", "")
    code = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query).get("code", [None])[0]
    if not code:
        raise RuntimeError("Code d'autorisation absent (HTTP %s)" % r.status_code)

    h = oauth_headers(str(uuid.uuid4()))
    h["Content-Type"] = "application/x-www-form-urlencoded"
    r = s.post(LOGIN_BASE + "/as/token.oauth2", data={
        "client_id": CLIENT_ID, "code": code, "code_verifier": verifier,
        "grant_type": "authorization_code", "redirect_uri": REDIRECT_URI,
    }, headers=h, timeout=TIMEOUT)
    if r.status_code >= 400:
        raise RuntimeError("Echange du jeton refuse (HTTP %s)" % r.status_code)
    tok = r.json()
    tok["expires_at"] = int(time.time()) + int(tok.get("expires_in", 3600))
    save_state(data_dir, {"device_guid": device_guid, "token": tok})


def get_token(data_dir):
    state = load_state(data_dir)
    tok = state.get("token")
    if not tok or "refresh_token" not in tok:
        raise AuthRequired("Pas de connexion au compte Mercedes")
    if tok.get("expires_at", 0) - time.time() > 120:
        return tok["access_token"]
    h = oauth_headers(str(uuid.uuid4()))
    h["Content-Type"] = "application/x-www-form-urlencoded"
    h["X-Device-Id"] = state.get("device_guid", str(uuid.uuid4()))
    h["X-Request-Id"] = str(uuid.uuid4())
    r = requests.post(LOGIN_BASE + "/as/token.oauth2",
                      data={"grant_type": "refresh_token", "refresh_token": tok["refresh_token"]},
                      headers=h, timeout=TIMEOUT)
    if r.status_code in (400, 401, 403):
        raise AuthRequired("Connexion Mercedes expiree, reconnectez le compte")
    r.raise_for_status()
    new = r.json()
    new.setdefault("refresh_token", tok["refresh_token"])
    new["expires_at"] = int(time.time()) + int(new.get("expires_in", 3600))
    state["token"] = new
    save_state(data_dir, state)
    return new["access_token"]


def api_headers(access_token):
    return {
        "Authorization": "Bearer " + access_token,
        "X-SessionId": str(uuid.uuid4()).upper(),
        "X-TrackingId": str(uuid.uuid4()).upper(),
        "ris-os-name": OS_NAME,
        "ris-os-version": OS_VERSION,
        "ris-application-version": APP_VERSION,
        "ris-sdk-version": SDK_VERSION,
        "X-ApplicationName": APP_NAME,
        "X-Locale": "fr-FR",
        "User-Agent": APP_UA,
    }


def widget_variants(token):
    base = api_headers(token)
    v2 = dict(base, **{"X-Locale": "de-DE", "Content-Type": "application/json; charset=UTF-8"})
    v3 = {"Authorization": "Bearer " + token, "User-Agent": APP_UA,
          "Accept-Language": "de-DE;q=1.0, en-DE;q=0.9"}
    v4 = dict(base, **{"Accept": "application/x-protobuf"})
    return [("app", base), ("app-de", v2), ("rcp", v3), ("protobuf", v4)]


def get_widget(vin, token, debug_log=None):
    last = None
    for name, h in widget_variants(token):
        r = requests.get("%s/v1/vehicle/%s/vehicleattributes" % (WIDGET_BASE, vin), headers=h, timeout=TIMEOUT)
        if debug_log is not None:
            debug_log.append("%s=%s %s" % (name, r.status_code, r.text[:200] if r.status_code >= 400 else len(r.content)))
        if r.status_code < 400:
            return r
        last = r
    raise RuntimeError("HTTP %s : %s" % (last.status_code, last.text[:300]))


def attr_value(attrs, *names):
    """Return (value, display_value, timestamp) for the first attribute found."""
    for n in names:
        a = attrs.get(n)
        if not isinstance(a, dict):
            continue
        meta = a.get("metadata") or {}
        # Seul VALUE_VALID (absent = 0 = valide) est fiable : VALUE_NOT_RECEIVED
        # renvoie la derniere valeur en cache (ex. 100 % d'une ancienne charge).
        if meta.get("status") not in (None, 0, "VALUE_VALID"):
            continue
        # format widget (VehicleAttributeStatus) : statut au premier niveau
        if a.get("status") not in (None, 0, "0", "VALUE_VALID"):
            continue
        val = next((a[k] for k in ("value", "int_value", "double_value", "bool_value", "string_value") if k in a), None)
        if val is None and "metadata" in a:
            val = 0  # proto3 : valeur 0 omise
        return val, a.get("display_value"), meta.get("timestamp") or a.get("timestamp_in_ms") or a.get("timestamp")
    return None, None, None


def to_number(v):
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return None


WS_URL = "wss://websocket.emea-prod.mobilesdk.mercedes-benz.com/v2/ws"


def ws_read(token, vins, wait=45, log=None):
    """Read the push VEP updates (same channel as the Mercedes app), then close."""
    import websocket  # websocket-client
    sid = str(uuid.uuid4()).upper()
    headers = [
        "Authorization: " + token,
        "APP-SESSION-ID: " + sid,
        "OUTPUT-FORMAT: PROTO",
        "X-SessionId: " + sid,
        "X-TrackingId: " + str(uuid.uuid4()).upper(),
        "ris-os-name: " + OS_NAME,
        "ris-os-version: " + OS_VERSION,
        "ris-sdk-version: " + SDK_VERSION,
        "ris-application-version: " + APP_VERSION,
        "X-ApplicationName: " + APP_NAME,
        "X-Locale: de-DE",
        "User-Agent: " + APP_UA,
    ]
    found = {}

    def soc_ok(v):
        a = found.get(v, {}).get("soc")
        if not isinstance(a, dict):
            return False
        if isinstance(a.get("metadata"), dict) or "value" in a:
            return attr_value({"soc": a}, "soc")[0] is not None
        return ws_value({"soc": a}, "soc")[0] is not None

    ws = websocket.create_connection(WS_URL, header=headers, timeout=15)
    try:
        end = time.time() + wait
        while time.time() < end and not all(soc_ok(v) for v in vins):
            try:
                op, data = ws.recv_data()
            except websocket.WebSocketTimeoutException:
                continue
            if op != websocket.ABNF.OPCODE_BINARY:
                continue
            msg = vehicle_events_pb2.PushMessage()
            msg.ParseFromString(data)
            kind = msg.WhichOneof("msg")
            if log is not None:
                log.append("ws:" + str(kind))
            ack = client_pb2.ClientMessage()
            if kind == "vehicle_status_updates":
                d = MessageToDict(msg, preserving_proto_field_name=True)
                cars = d.get("vehicle_status_updates", {}).get("vehicle_status_updates") or {}
                for vin, car in cars.items():
                    cur = found.setdefault(vin, {})
                    for k, val in car.items():
                        # ne pas ecraser une valeur valide par une valeur non recue
                        if isinstance(val, dict) and isinstance(cur.get(k), dict) and \
                                attr_value({k: val}, k)[0] is None and attr_value({k: cur[k]}, k)[0] is not None:
                            continue
                        cur[k] = val
                ack.acknowledge_vehicle_status_updates.sequence_number = msg.vehicle_status_updates.sequence_number
            elif kind == "vepUpdates":
                d = MessageToDict(msg, preserving_proto_field_name=True)
                for vin, upd in (d.get("vepUpdates", {}).get("updates") or {}).items():
                    found.setdefault(vin, {}).update(upd.get("attributes") or {})
                ack.acknowledge_vep_updates_by_vin.sequence_number = msg.vepUpdates.sequence_number
            else:
                continue
            ws.send_binary(ack.SerializeToString())
    finally:
        try:
            ws.close()
        except Exception:  # noqa
            pass
    return found


def ws_value(attrs, name):
    a = attrs.get(name)
    if not isinstance(a, dict):
        return None, None, None
    st = a.get("status")
    if st not in (None, 0, "VALID", "0"):
        return None, None, None
    val = next((a[k] for k in ("value", "int_value", "double_value", "bool_value", "string_value") if k in a), 0)
    return val, a.get("display_value"), a.get("timestamp") or a.get("timestamp_in_ms")


class RateLimited(Exception):
    pass


def _block_set(data_dir, blocked):
    st = load_state(data_dir)
    if blocked:
        n = int(st.get("ws_block_count", 0)) + 1
        st["ws_block_count"] = n
        st["ws_block_until"] = int(time.time()) + min(3600 * (2 ** (n - 1)), 6 * 3600)
    else:
        st.pop("ws_block_count", None)
        st.pop("ws_block_until", None)
    save_state(data_dir, st)
    return st.get("ws_block_until")


def status(data_dir, debug=False):
    until = int(load_state(data_dir).get("ws_block_until", 0))
    if until > time.time():
        # Mercedes a limite les connexions (429) : on attend au lieu d'insister
        raise RateLimited("Mercedes limite les connexions, nouvel essai apres %s"
                          % time.strftime("%H:%M", time.localtime(until)))
    token = get_token(data_dir)
    h = api_headers(token)
    r = requests.get(REST_BASE + "/v2/vehicles", headers=h, timeout=TIMEOUT)
    if r.status_code in (401, 403):
        raise AuthRequired("Acces refuse par Mercedes, reconnectez le compte")
    r.raise_for_status()
    md = r.json() or {}
    cars = list(md.get("assignedVehicles", []))
    for fleet in md.get("fleets", []):
        cars.extend(fleet.get("bookedVehicles", []))

    vins = [c.get("vin") or c.get("fin") for c in cars if c.get("vin") or c.get("fin")]
    dlog = []
    wsdata = {}
    try:
        wsdata = ws_read(token, vins, log=dlog)
        _block_set(data_dir, False)
    except Exception as e:  # noqa
        dlog.append("ws error: %s: %s" % (type(e).__name__, str(e)[:120]))
        if "429" in str(e):
            until = _block_set(data_dir, True)
            raise RateLimited("Mercedes limite les connexions (429), nouvel essai apres %s"
                              % time.strftime("%H:%M", time.localtime(until)))

    vehicles = []
    for car in cars:
        vin = car.get("vin") or car.get("fin")
        if not vin:
            continue
        item = {"tries": dlog} if debug else {}
        raw = wsdata.get(vin) or {}
        diag = {"ws_soc": raw.get("soc"), "ws_nb_attr": len(raw),
                "ws_soc_keys": sorted(k for k in raw if "soc" in k.lower())[:15]}
        item.update({"vin": vin, "name": car.get("licensePlate") or car.get("salesRelatedInformation", {})
                .get("baumuster", {}).get("baumusterDescription") or vin})
        try:
            attrs = wsdata.get(vin)
            soc = None
            if attrs:
                getv = attr_value if isinstance((attrs.get("soc") or {}).get("metadata"), dict) or "value" in (attrs.get("soc") or {}) else ws_value
                soc, _, ts = getv(attrs, "soc")
                rng, rng_disp, _ = getv(attrs, "rangeelectric")
                chg, _, _ = getv(attrs, "chargingactive")
                if chg is None and "chargingactive" in attrs:
                    chg = False
                chgst, _, _ = getv(attrs, "chargingstatus")
                item["source"] = "websocket"
            if soc is None:
                # websocket absent ou valeur non valide : lecture widget
                r = get_widget(vin, token, dlog)
                msg = vehicle_events_pb2.VehicleStatusUpdate()
                msg.ParseFromString(r.content)
                attrs = MessageToDict(msg, preserving_proto_field_name=True).get("attributes", {})
                soc, _, ts = attr_value(attrs, "soc")
                rng, rng_disp, _ = attr_value(attrs, "rangeelectric", "range_electric")
                chg, _, _ = attr_value(attrs, "chargingactive", "charging_active")
                chgst, _, _ = attr_value(attrs, "chargingstatus", "charging_status")
                item["source"] = "widget"
            if soc is None:
                raise RuntimeError("niveau de batterie absent de la reponse Mercedes")
            item.update({
                "soc": to_number(soc),
                "range": to_number(rng_disp) if to_number(rng_disp) is not None else to_number(rng),
                "charging": (str(chg).lower() in ("true", "1")) if chg is not None
                else (any(x in str(chgst) for x in ("CHARGING_ACTIVE", "_CHARGING")) and "NO_CHARGING" not in str(chgst)) if chgst else None,
                "charging_status": chgst,
                "timestamp": ts,
            })
            if debug:
                item["keys"] = sorted(k for k in attrs if any(x in k.lower() for x in ("soc", "rang", "charg")))
        except Exception as e:  # noqa
            item["error"] = "Lecture impossible : %s" % e
            diag["trace"] = [str(x)[:300] for x in dlog[-25:]]
            item["diag"] = diag
        vehicles.append(item)
    return vehicles


def images(data_dir, out_dir):
    """Download the car pictures shown in the Mercedes app (zip) and extract them."""
    import io
    import zipfile
    token = get_token(data_dir)
    r = requests.get(REST_BASE + "/v2/vehicles", headers=api_headers(token), timeout=TIMEOUT)
    r.raise_for_status()
    md = r.json() or {}
    cars = list(md.get("assignedVehicles", []))
    for fleet in md.get("fleets", []):
        cars.extend(fleet.get("bookedVehicles", []))
    res = {}
    for car in cars:
        vin = car.get("vin") or car.get("fin")
        if not vin:
            continue
        rr = requests.get("%s/v1/vehicle/%s/topviewimage" % (REST_BASE, vin), headers=api_headers(token), timeout=60)
        if rr.status_code >= 400:
            res[vin] = {"error": "HTTP %s" % rr.status_code}
            continue
        target = os.path.join(out_dir, vin[-6:])
        os.makedirs(target, exist_ok=True)
        files = []
        ctype = rr.headers.get("content-type", "")
        if rr.content[:2] == b"PK":
            with zipfile.ZipFile(io.BytesIO(rr.content)) as z:
                for n in z.namelist():
                    base = os.path.basename(n)
                    if not base or not base.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                        continue
                    with open(os.path.join(target, base), "wb") as f:
                        f.write(z.read(n))
                    files.append(base)
        else:
            ext = ".png" if "png" in ctype else ".jpg"
            with open(os.path.join(target, "topview" + ext), "wb") as f:
                f.write(rr.content)
            files.append("topview" + ext)
        res[vin[-6:]] = sorted(files)
    return res


def main():
    if len(sys.argv) < 3:
        out({"ok": False, "error": "usage: mercedes.py login|status <data_dir>"}, 2)
    cmd, data_dir = sys.argv[1], sys.argv[2]
    try:
        if cmd == "login":
            email = os.environ.get("MB_EMAIL", "").strip()
            password = os.environ.get("MB_PASSWORD", "")
            if not email or not password:
                out({"ok": False, "error": "E-mail ou mot de passe manquant"})
            login(data_dir, email, password)
            out({"ok": True, "vehicles": status(data_dir)})
        elif cmd == "images":
            out({"ok": True, "images": images(data_dir, os.environ.get("MB_IMG_DIR", os.path.join(data_dir, "img")))})
        elif cmd in ("status", "debug"):
            out({"ok": True, "vehicles": status(data_dir, debug=(cmd == "debug"))})
        else:
            out({"ok": False, "error": "commande inconnue"}, 2)
    except AuthRequired as e:
        out({"ok": False, "auth_required": True, "error": str(e)})
    except Exception as e:  # noqa: BLE001
        out({"ok": False, "error": "%s: %s" % (type(e).__name__, e)})


if __name__ == "__main__":
    main()
