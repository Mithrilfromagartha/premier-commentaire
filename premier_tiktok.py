#!/usr/bin/env python3
"""Recopie sur TikTok le premier commentaire YouTube d'un post Zernio, juste après sa sortie.

Tourne dans GitHub Actions (dépôt public Mithrilfromagartha/premier-commentaire, toutes les 5 min
de 17 h à 22 h 55 de Paris, clés ZERNIO_API_KEY_* en secrets), sans Claude ni liste : le texte vient du
champ firstComment du post. Ce fichier est recopié tel quel dans ce dépôt : l'y mettre à jour après
toute modification (Scrapping/_tools/commentaires/README.md).

  python premier_tiktok.py --simulation   n'envoie rien
  python premier_tiktok.py                envoie

Un post n'est traité qu'une fois publié sur TikTok, s'il est sorti depuis DEBUT et depuis moins
de FENETRE_H heures. Aucun envoi si le même texte figure déjà sous la vidéo.
"""
import hashlib, json, os, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

API = "https://zernio.com/api"
DEBUT = "2026-11-04T23:00"  # 05/11 à 0 h, heure de Paris
FENETRE_H = 6
MAX_CAR = 150
CHAINES = ["BJORN", "CLEM", "KUNGFU", "CRASHTEST", "SIMULATEUR", "EMERVEILLEMENT"]


def appel(chemin, cle, corps=None, entetes=None):
    h = {"User-Agent": "videos-commentaires", "Authorization": "Bearer " + cle, **(entetes or {})}
    data = None
    if corps is not None:
        data = json.dumps(corps, ensure_ascii=False).encode("utf-8")
        h["Content-Type"] = "application/json; charset=utf-8"
    with urllib.request.urlopen(urllib.request.Request(API + chemin, data=data, headers=h), timeout=60) as r:
        return json.load(r)


def posts_recents(cle, limite):
    """Posts publiés ou partiels sortis après `limite`, la liste Zernio allant du plus récent au plus ancien."""
    for statut in ("published", "partial"):
        curseur = None
        while True:
            q = {"status": statut, "limit": 50}
            if curseur:
                q["cursor"] = curseur
            d = appel("/v1/posts?" + urllib.parse.urlencode(q), cle)
            posts = d.get("posts") or []
            for p in posts:
                if p.get("scheduledFor", "") >= limite:
                    yield p
            curseur = (d.get("pagination") or {}).get("nextCursor")
            if not curseur or not posts or posts[-1].get("scheduledFor", "") < limite:
                break


def textes_sous_video(cle, compte, video):
    textes, suite = set(), {}
    for _ in range(40):
        q = {"accountId": compte, "limit": 100, **suite}
        d = appel(f"/v1/inbox/comments/{video}?" + urllib.parse.urlencode(q), cle)
        for c in d.get("comments") or []:
            textes.add((c.get("text") or c.get("message") or c.get("content") or "").strip())
        pag = d.get("pagination") or {}
        if not pag.get("hasMore") or not pag.get("cursor"):
            break
        suite = {"cursor": pag["cursor"]}
        time.sleep(0.3)
    return textes


def compte_de(x):
    a = x["accountId"]
    return a if isinstance(a, str) else a["_id"]


def traite_chaine(nom, cle, limite, simulation):
    envoyes = 0
    for p in posts_recents(cle, limite):
        pf = {x["platform"]: x for x in p.get("platforms", [])}
        tt, yt = pf.get("tiktok"), pf.get("youtube")
        if not tt:
            continue
        # Texte du champ YouTube ; à défaut (post TikTok seul, ex. carrousel), celui du champ TikTok.
        source = yt if yt else tt
        texte = ((source.get("platformSpecificData") or {}).get("firstComment") or "").strip()
        video = tt.get("platformPostId")
        if not texte:
            print(f"{nom} {p['_id']} : pas de firstComment, rien à faire")
            continue
        if tt.get("status") != "published" or not video:
            print(f"{nom} {p['_id']} : pas encore publié sur TikTok ({tt.get('status')})")
            continue
        if len(texte) > MAX_CAR:
            print(f"{nom} {p['_id']} : texte trop long, ignoré")
            continue
        compte = compte_de(tt)
        if texte in textes_sous_video(cle, compte, video):
            print(f"{nom} {p['_id']} : déjà posté")
            continue
        if simulation:
            print(f"[simulation] {nom} {video} : {texte}")
            continue
        idem = hashlib.sha256(f"premier|{video}|{texte}".encode("utf-8")).hexdigest()[:40]
        d = appel(f"/v1/inbox/comments/{video}", cle, {"accountId": compte, "message": texte},
                  {"Idempotency-Key": idem})
        cid = (d.get("data") or {}).get("commentId", "?")
        print(f"ENVOYÉ {nom} {tt.get('platformPostUrl')} commentId={cid} : {texte}")
        envoyes += 1
        time.sleep(5)
    return envoyes


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    simulation = "--simulation" in sys.argv
    maintenant = datetime.now(timezone.utc)
    limite = max(DEBUT, (maintenant - timedelta(hours=FENETRE_H)).strftime("%Y-%m-%dT%H:%M"))
    total = erreurs = 0
    for nom in CHAINES:
        cle = os.environ.get("ZERNIO_API_KEY_" + nom)
        if not cle:
            print(f"{nom} : clé absente")
            erreurs += 1
            continue
        try:
            total += traite_chaine(nom, cle, limite, simulation)
        except urllib.error.HTTPError as e:
            print(f"{nom} : ERREUR HTTP {e.code} {e.read()[:300].decode('utf-8', 'replace')}")
            erreurs += 1
    print(f"Bilan : {total} envoyés, {erreurs} chaînes en erreur, depuis {limite} UTC")


if __name__ == "__main__":
    main()
