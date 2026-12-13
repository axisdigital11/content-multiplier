# Local transcription (only when you can run commands on the user's computer)

Use this when you can run shell commands on the user's own machine (Claude Code, a terminal) and the user has a video or audio file, or says they have one. It turns the file into text on their computer, free, and the file never leaves the machine. In a chat without a shell (claude.ai web, desktop or mobile app) you can't do this: use the Gemini route in SKILL.md instead.

The model is ivrit.ai's Whisper large-v3-turbo, tuned for Hebrew (Apache-2.0 license, about 1.6GB, downloaded once):
`https://huggingface.co/ivrit-ai/whisper-large-v3-turbo-ggml/resolve/main/ggml-model.bin`

Keep it in one fixed place so every later run finds it:
- Folder: `~/.cache/whisper-models/` (on Windows `C:\Users\<name>\.cache\whisper-models\`)
- File name: `ivrit-large-v3-turbo.bin`

## The flow

1. **Find the file.** If they only said "I have a video", ask for the file path, or tell them they can drag the file into the chat to paste its path.
2. **Check what already exists**, quietly, before asking anything:
   - Is the model file there and about 1.6GB? (a much smaller file is a broken download: resume it)
   - Is `ffmpeg` installed, and does it have the whisper filter? Run `ffmpeg -hide_banner -filters` and look for a line with `whisper`.
   - On a Mac without that filter: is `whisper-cli` installed?
3. **If everything is there**, say in one line that you're transcribing locally, and do it.
4. **If something is missing**, ask once, in plain words, with what and how big. For example in Hebrew:
   > כדי לתמלל את הסרטון אצלך במחשב, בחינם ובלי להעלות אותו לשום מקום, צריך להוריד פעם אחת את מודל התמלול העברי של ivrit.ai (1.6GB, כמה דקות). להוריד?
   > אם לא בא לך להוריד, אפשר גם לתמלל ב-Gemini בדקה.

   If ffmpeg is missing too, include it in the same question. Download or install only after a clear yes. If they prefer not to, give the Gemini route from SKILL.md.
5. **Install what's missing** (after the yes):
   - Model, any system (resumes if interrupted):
     `mkdir -p ~/.cache/whisper-models && curl -L -C - -o ~/.cache/whisper-models/ivrit-large-v3-turbo.bin https://huggingface.co/ivrit-ai/whisper-large-v3-turbo-ggml/resolve/main/ggml-model.bin`
     Then check the size is about 1.6GB.
   - ffmpeg on Windows: `winget install Gyan.FFmpeg` (this full build includes the whisper filter). The user may need to open a new terminal afterwards for `ffmpeg` to be found.
   - Mac: `brew install ffmpeg whisper.cpp` (Homebrew's ffmpeg has no whisper filter, so on a Mac transcription runs through `whisper-cli` from `whisper.cpp`).
   - Linux: install ffmpeg from the package manager. If its ffmpeg has no whisper filter, build or install whisper.cpp and use `whisper-cli` as on a Mac.
6. **Transcribe.**
   - **With ffmpeg's whisper filter (Windows, and any ffmpeg that has it).** Run it from inside the model folder and use plain relative names inside the filter, because a drive letter like `C:` breaks the filter syntax. Only the input path is absolute:
     ```
     cd ~/.cache/whisper-models
     ffmpeg -hide_banner -loglevel error -y -i "<full path to the video>" -vn -af "whisper=model=ivrit-large-v3-turbo.bin:language=he:queue=10:destination=transcript.srt:format=srt" -f null -
     ```
   - **With whisper-cli (Mac or Linux):**
     ```
     ffmpeg -y -i "<full path to the video>" -ar 16000 -ac 1 -c:a pcm_s16le /tmp/cm-audio.wav
     whisper-cli -m ~/.cache/whisper-models/ivrit-large-v3-turbo.bin -l he -f /tmp/cm-audio.wav -otxt -of /tmp/cm-transcript
     ```
     (If `whisper-cli` isn't found, the binary may be named `whisper-cpp`.)
   - Language: `he` for Hebrew. For a source in another language use `auto`. The model is tuned for Hebrew, so other languages may come out a bit weaker.
   - Speed depends on the computer: with a graphics card a one-minute reel can take a few seconds; on a plain CPU expect roughly as long as the video itself. If the video is longer than a few minutes, say so before you start.
7. **Clean it up and use it.** Take only the spoken text (drop SRT numbers and timestamps), join the short lines into sentences, and keep the wording exactly as said: slang, repetitions and all, because that's the voice. Don't fix or summarise it. Speech recognition can mishear names, brands and numbers. If one looks off, ask about it in one line rather than guessing, and never "correct" a number yourself.
8. **Continue the normal run** (SKILL.md step 2) with the transcript as the source. Mention in one line that you transcribed locally, and offer to show the full transcript if they want it.

Never send the file anywhere, never upload it to an online service from here, and never run the download without that yes.
