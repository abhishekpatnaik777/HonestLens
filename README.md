# Honest Lens

Honest Lens checks claims in a voice-and-text conversation. Each chat locks to one subject after you confirm it.

## Run locally

With Docker Desktop or Docker Engine and Compose running, start the app from this directory:

```sh
docker compose up
```

Open [Honest Lens](http://localhost:3000). The first build downloads the Python base image.

After pulling or editing the source, run `docker compose up --build` to rebuild the image. The current UI starts with **“What do you want to verify?”**

## Enable live research and transcription

The sample mode works without credentials. Live web research and microphone transcription use an **OpenAI API key**.

### 1. Create an OpenAI API key

1. Sign in on the [OpenAI Platform API Keys page](https://platform.openai.com/api-keys).
2. Select the project you want to use, then choose **Create new secret key**. Name it something you will recognize, such as `Honest Lens local`.
3. Copy the secret when it appears. The Platform shows the full secret only when you create it. If you lose it, create a replacement. [OpenAI API key help](https://help.openai.com/en/articles/4936850-where-do-i-find-my-openai-api-key)
4. If your API organization needs credits or a payment method, configure them in [API billing](https://platform.openai.com/settings/organization/billing/overview). API billing is separate from a ChatGPT subscription. [OpenAI billing help](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform)

### 2. Add the key locally

In Terminal, go to the folder containing `compose.yaml`. For the local Mac checkout:

```sh
cd ~/Desktop/HonestLens
touch .env
chmod 600 .env
nano .env
```

Add this line and replace the placeholder with your actual key. If the line already exists, edit it in place.

```dotenv
OPENAI_API_KEY=paste_your_secret_key_here
```

In Nano, press **Ctrl+O**, **Enter**, then **Ctrl+X** to save and exit. The repository ignores `.env`. Keep the actual key in that local file and out of GitHub, screenshots, and shared logs.

### 3. Start and verify

Run these commands from the same folder. The first command clears any previously exported key in this terminal so Compose uses the value from `.env`.

```sh
unset OPENAI_API_KEY
docker compose up --build -d
docker compose ps
```

Reload [Honest Lens](http://localhost:3000). The header should show **Live research**. Send a short text claim and confirm its subject to verify the key works. The header alone only confirms a key was configured. If the app cannot complete a live request, check API billing and the key's project permissions. For troubleshooting, run `docker compose logs --tail=50 honest-lens`.

### Replace or rotate the key

1. Create a replacement secret on the [OpenAI Platform API Keys page](https://platform.openai.com/api-keys).
2. From the project folder, run `nano .env` and replace the existing `OPENAI_API_KEY` value. Save the file.
3. Recreate the container so it reads the new key. This clears the app's in-memory chats.

   ```sh
   unset OPENAI_API_KEY
   docker compose up -d --force-recreate
   ```

4. Confirm that a live request works, then revoke the old key if nothing else uses it. If a key was exposed publicly, revoke it immediately. [OpenAI API key safety](https://help.openai.com/en/articles/5112595-best-practices-for-api-key-safety)

To return to sample mode, remove the key line from `.env` and repeat the recreate commands. You can optionally set `OPENAI_MODEL` in `.env` to a Responses API model that supports web search. The default is `gpt-5.4-mini`. [Web search integration reference](https://developers.openai.com/api/docs/guides/tools-web-search)

## How to use it

1. Type or paste what you heard, or click **Record**. Allow OpenAI audio processing when prompted, then click **Stop and send** when you're finished.
2. Select a suggested subject under **What do you want to check?** One click locks the chat. If the options miss your intent, choose **Rephrase my message**. If the subject is unclear, answer the follow-up to get new suggestions.
3. Honest Lens automatically checks the original message. Keep asking about the same subject by voice or text. A directly relevant comparison is allowed. Unrelated messages receive “This question is out of the context.” with no web search.
4. Choose **New chat** to investigate a different subject. The prior subject cannot be edited. The server keeps chat state in memory until restart.

Without a key, the app opens in sample mode. Use **Try sample message** to try the subject lock and a canned report. Microphone transcription and live answers are disabled. In live mode, chat text is sent to OpenAI for topic detection, scope checks and research. Audio is sent only after consent, and the app does not write recordings or chats to disk.

For development, run `python3 -B app.py` with Python 3.13 or newer. No frontend build step is needed. Run `python3 -B -m unittest` for the chat regression tests.
