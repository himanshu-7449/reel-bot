# Free Reel Bot (100% free tools)

Gemini (script) -> edge-tts (voice) -> Pexels (footage) -> moviepy (video) -> Instagram Graph API (post), scheduled by GitHub Actions.

## One-time setup checklist
1. **Instagram**: switch to a Professional (Creator/Business) account, link it to a Facebook Page.
2. **Meta developer app**: developers.facebook.com -> create app -> add Instagram API / Graph API -> get your **IG User ID** and a **long-lived access token** (permissions: instagram_basic, instagram_content_publish, pages_show_list). Tokens last ~60 days; refresh before expiry.
3. **Gemini key**: aistudio.google.com -> Get API key (free tier).
4. **Pexels key**: pexels.com/api -> free key.
5. **GitHub**: create a **public** repo (Instagram must fetch the video from a public URL), upload this folder.
6. Repo -> Settings -> Secrets and variables -> Actions -> add: GEMINI_API_KEY, PEXELS_API_KEY, IG_USER_ID, IG_ACCESS_TOKEN.
7. Edit `config.yaml` (niche, audience, tone, voice).
8. Test: Actions tab -> "Daily Reel" -> Run workflow. First, set `auto_post: false` and change the workflow's post step if you only want to preview the video (download from the `out/` folder).

## Notes
- Stock footage from Pexels is free to use, but check their license for your use.
- Keep a quick eye on the first few videos before trusting it fully.
