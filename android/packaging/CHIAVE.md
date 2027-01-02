# La chiave di firma dell'APK · The APK signing key

Android accetta un aggiornamento solo se è firmato con la stessa chiave della versione installata. La chiave si crea una volta
sola, resta a chi pubblica l'app e non entra mai nel repository: GitHub ne riceve una copia come «segreto», che nessuno può
rileggere. **Chi la perde non può più pubblicare aggiornamenti**: chi ha l'app dovrebbe disinstallarla e reinstallarla.

Nel certificato c'è solo la parola «Pergamena»: nessun nome di persona.

## 1. Creare la chiave (una volta)

Su Mac, nel Terminale. Su Windows gli stessi comandi funzionano in «Git Bash», che si installa con
[Git per Windows](https://git-scm.com/download/win).

```sh
mkdir -p ~/pergamena-chiave && cd ~/pergamena-chiave
openssl req -x509 -newkey rsa:4096 -sha256 -days 10950 -nodes -subj "/CN=Pergamena" -keyout chiave.pem -out certificato.pem
openssl pkcs12 -export -name pergamena -inkey chiave.pem -in certificato.pem -out pergamena-android.p12 -keypbe PBE-SHA1-3DES -certpbe PBE-SHA1-3DES -macalg sha1
rm chiave.pem
```

Il secondo comando `openssl` chiede due volte una password: sceglila lunga e conservala in un gestore di password.
Alla fine nella cartella restano `pergamena-android.p12` (la chiave, protetta dalla password) e `certificato.pem`
(la parte pubblica, non segreta).

## 2. Metterla al sicuro

Copia `pergamena-android.p12` in almeno due posti tuoi (per esempio il gestore di password e un disco esterno).
Non mandarla per posta o in chat e non metterla nel repository.

## 3. Darla a GitHub

Nel repository: **Settings → Secrets and variables → Actions → New repository secret**. Servono due segreti.

| Nome | Valore |
|---|---|
| `ANDROID_KEYSTORE` | il file in base64: su Mac `base64 -i pergamena-android.p12 \| pbcopy`, in Git Bash `base64 -w0 pergamena-android.p12 \| clip`, poi incolla |
| `ANDROID_KEYSTORE_PASSWORD` | la password scelta al punto 1 |

## 4. Preparare e pubblicare l'APK

Pagina **Actions → Android → Run workflow**. Senza spunta, gli APK firmati finiscono in una bozza di release chiamata
`android-v…`, che vede solo chi gestisce il repository: si può scaricare e provare. Rilanciando con la spunta
**«Pubblica l'APK»** la bozza diventa pubblica. È segnata come «pre-release» e non prende il posto della versione per
computer nella pagina «latest».

Se il lavoro «release» si ferma dicendo che la chiave non si apre, la password del segreto non è quella della chiave
oppure il testo incollato non è completo: basta rifare il punto 3.

---

**In short (English).** Create a PKCS12 key once with the two `openssl` commands above (alias `pergamena`, subject
`CN=Pergamena`), keep it and its password safe and out of the repository, and add it to the repository secrets as
`ANDROID_KEYSTORE` (base64 of the file) and `ANDROID_KEYSTORE_PASSWORD`. Then *Actions → Android → Run workflow* builds the
signed APKs into a draft release `android-v…`; ticking "Pubblica l'APK" publishes it as a pre-release that never becomes `latest`.
