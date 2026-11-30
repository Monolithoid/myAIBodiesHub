"""
web — the /stories/… routes of the control room (the token is checked by regie.py).

  GET  /stories/list                      {"stories": [...]}
  GET  /stories/state?story=              state of the player (bookmark of ?story= when stopped)
  POST /stories/play  {"story"}
  GET  /stories/settings                  {"chat_delay_s"}
  POST /stories/settings {"chat_delay_s"} seconds between two viewers' messages answered
                                          during a reading, applied from the next passage
  POST /stories/pause
  POST /stories/stop
  POST /stories/seek  {"story", "unit": "passage"|"chapter", "delta": -1|1}
  GET  /stories/casting?story=            characters, their voice slot, voice of each slot
  POST /stories/casting {"story", "characters": {id: slot}, "voices": {slot: voice}}
  GET  /stories/books                     imported books and the preparation running
  GET  /stories/book?story=               description and chapters of a book
  POST /stories/import {"story", "title", "author", "year", "filename", "content" (base64),
                        "rule"?}
  POST /stories/book   {"story", "title", "author", "year"}
  POST /stories/prepare {"story", "chapter" (number or "all" those left), "overwrite"?}
                        or {"story", "stop": true}: no chapter after the current one
  GET  /stories/sounds?story=             sounds the story asks for, and the bank's files
  GET  /stories/sounds/file?name=         {"name", "content" (base64)}: to listen to it
  POST /stories/sounds/upload {"name", "content" (base64 MP3)}: a new file of the bank
  POST /stories/sound  {"story", "chapter", "seg", "file" (bank file, "" = none), "remove"?}

Answers: the player's state, or 409 {"error", ...state} for a refused command.
"""

import os
import threading

import base64

from storyteller import books, settings, sounds, voices
from storyteller import player as player_module

STORIES_DIR = os.environ.get("STORIES_DIR", "/data/stories")


class StoryRoutes:

    def __init__(self, env=os.environ, log=lambda text: None, llm=None):
        self.root = env.get("STORIES_DIR", "").strip() or STORIES_DIR
        self.env = env
        self.log = log
        self._player = None
        self._lock = threading.Lock()
        self.preparation = books.Preparation(llm or (lambda: books.llm_client(self.env)), log)
        self._files = threading.Lock()      # one change of a story's files at a time

    def player(self) -> player_module.Player:
        """Built at the first request: the volume may be missing (stories unused)."""
        with self._lock:      # one reader only, whatever the first requests
            if self._player is None:
                os.makedirs(self.root, exist_ok=True)
                self._player = player_module.Player(
                    player_module.Library(self.root),
                    player_module.Bookmarks(os.path.join(self.root, "bookmarks.db")),
                    player_module.BodyGateway(
                        self.env.get("BODY_GATEWAY_URL", "").strip() or "http://chat-relay:8095"),
                    player_module.GameMasterActivity(
                        self.env.get("GAME_MASTER_URL", "").strip() or "http://game-master:8098",
                        self.env.get("GAME_TOKEN", "").strip()),
                    log=self.log, chat_delay=lambda: settings.chat_delay(self.root))
            return self._player

    def get(self, path: str, query: dict) -> tuple[int, dict]:
        try:
            if path == "/stories/list":
                return 200, {"stories": self.player().library.list()}
            if path == "/stories/state":
                return 200, self.player().state(query.get("story", [""])[0])
            if path == "/stories/settings":
                return 200, settings.load(self.player().library.root)
            if path == "/stories/casting":
                library = self.player().library
                story = library.load(query.get("story", [""])[0])
                return 200, voices.casting(library.root / story.id)
            if path == "/stories/books":
                return 200, {"books": books.listing(self.player().library.root),
                             "job": self.preparation.state()}
            if path == "/stories/book":
                root = self.player().library.root
                return 200, books.describe(root, query.get("story", [""])[0])
            if path == "/stories/sounds":
                library = self.player().library
                story = library.load(query.get("story", [""])[0])
                return 200, sounds.listing(library.root, library.root / story.id)
            if path == "/stories/sounds/file":
                name = query.get("name", [""])[0]
                mp3 = sounds.read(self.player().library.root, name)
                return 200, {"name": name, "content": base64.b64encode(mp3).decode()}
        except (player_module.PlayerError, ValueError) as e:
            return 409, {"error": str(e)}
        except OSError as e:
            return 503, {"error": f"histoires indisponibles : {e}"}
        return 404, {"error": "not found"}

    def post(self, path: str, body: dict) -> tuple[int, dict]:
        try:
            player = self.player()
            story = str(body.get("story") or "")
            if path == "/stories/play":
                return 200, player.play(story)
            if path == "/stories/pause":
                return 200, player.pause()
            if path == "/stories/stop":
                return 200, player.stop()
            if path == "/stories/seek":
                return 200, player.seek(str(body.get("unit")), body.get("delta"), story)
            if path == "/stories/settings":
                try:
                    with self._files:
                        return 200, settings.save(player.library.root, body)
                except ValueError as e:
                    return 409, {"error": str(e)}
            if path == "/stories/sounds/upload":
                try:
                    with self._files:
                        return 200, sounds.add(player.library.root, body.get("name"),
                                               body.get("content"))
                except ValueError as e:
                    return 409, {"error": str(e)}
            if path in ("/stories/casting", "/stories/import", "/stories/book",
                        "/stories/prepare", "/stories/sound"):
                try:
                    with self._files:
                        return 200, self._change(player, path, story, body)
                except (player_module.PlayerError, ValueError) as e:
                    return 409, {"error": str(e)}
        except player_module.PlayerError as e:
            return 409, {**self.player().state(), "error": str(e)}
        except OSError as e:
            return 503, {"error": f"histoires indisponibles : {e}"}
        return 404, {"error": "not found"}

    def _change(self, player, path: str, story: str, body: dict) -> dict:
        """The routes that write a story's files; refused while it is being prepared."""
        root = player.library.root
        if path == "/stories/prepare":
            if body.get("stop") is True:
                self.preparation.stop(story)
            else:
                self.preparation.start(root, story, body.get("chapter"),
                                       body.get("overwrite") is True)
            return self.preparation.state()
        if self.preparation.busy(story):
            raise ValueError("un chapitre de ce livre est en préparation")
        if path == "/stories/casting":
            directory = root / player.library.load(story).id
            return player.edit(story, lambda: voices.save(
                directory, body.get("characters", {}), body.get("voices", {})))
        if path == "/stories/import":
            return player.edit(story, lambda: books.add(root, body))
        if path == "/stories/sound":
            directory = root / player.library.load(story).id
            return player.edit(story, lambda: sounds.assign(root, directory, body))
        return player.edit(story, lambda: books.update(root, body))
