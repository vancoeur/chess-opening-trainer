"""Zugfolgen »wie im Buch« (Design-Red-Team 2026-12-01, Schritt 2).

Statt einer Treppe (ein Halbzug pro immer weiter eingerückter Zeile) stehen die Züge als
umbrechender Text: eine Zeile pro gerader Strecke, eingerückt nur an echten Verzweigungen
(höchstens ``MAX_INDENT`` Stufen, danach bricht der Text nur noch um). Jeder Zug ist anklickbar. Es gibt nie seitliches Scrollen.

Signale: ``groupActivated(group)`` (Variantenkopf angeklickt), ``moveActivated(group, node)``,
``trainRequested(group)`` (»▶ üben« am Kopf)."""
from __future__ import annotations

import html

from opening_trainer.comments import clean_comment_text

from PySide6 import QtCore, QtGui, QtWidgets

from opening_trainer.tree_session import book_move_text, outline_segments
from qt_app.i18n import t

MAX_INDENT = 6          # Stufen; danach nicht weiter einrücken (Text bricht ohnehin um)
INDENT_PX = 18


class MoveTextView(QtWidgets.QTextBrowser):
    groupActivated = QtCore.Signal(object)
    moveActivated = QtCore.Signal(object, object)
    trainRequested = QtCore.Signal(object)

    def __init__(self, parent=None, show_heads: bool = True) -> None:
        super().__init__(parent)
        # ohne Köpfe (Repertoire-Editor): nur der Zugtext, immer ganz aufgeklappt
        self._show_heads = show_heads
        self.setObjectName("reptree")
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setLineWrapMode(QtWidgets.QTextEdit.WidgetWidth)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)   # nie seitlich scrollen
        self.anchorClicked.connect(self._on_anchor)
        self._groups: list = []
        self._expanded: set = set()
        self._selected: tuple | None = None            # (Gruppe, node_id) oder (Gruppe, None) = Kopf
        self._germ = lambda s: s
        self._colors = {"accent": "#3a86c8", "muted": "#5f6a76", "text": "#1b232c", "sel": "#cee2f6",
                        "bad": "#c0392b"}
        self._nodes: dict = {}                          # (Gruppe, node_id) -> Knoten

    # ---------- Daten ----------
    def set_colors(self, colors: dict) -> None:
        self._colors.update(colors)
        self._render()

    def set_groups(self, groups: list, germ=None) -> None:
        self._groups = list(groups)
        self._germ = germ or (lambda s: s)
        self._expanded = set()
        self._selected = None
        self._nodes = {}
        for gi, g in enumerate(self._groups):
            def walk(nodes):
                for n in nodes:
                    self._nodes[(gi, n["node_id"])] = n
                    walk(n["children"])
            walk(g["nodes"])
        self._render()

    def group_count(self) -> int:
        return len(self._groups)

    def groups(self) -> list:
        return list(self._groups)

    def is_expanded(self, gi: int) -> bool:
        return gi in self._expanded

    def set_expanded(self, gi: int, on: bool = True) -> None:
        (self._expanded.add if on else self._expanded.discard)(gi)
        self._render()

    def expand_all(self) -> None:
        self._expanded = set(range(len(self._groups)))
        self._render()

    def move_entries(self) -> list:
        """(Gruppe, Knoten) aller Züge — für Tests und Tastatur."""
        return [(self._groups[gi], n) for (gi, _nid), n in self._nodes.items()]

    def select_node(self, node_id, gi: int = 0) -> None:
        """Zug markieren, OHNE ein Signal auszulösen (das Brett hat ihn schon), und
        ihn sichtbar halten: steht er schon im Bild, bleibt die Ansicht ruhig; sonst
        wird er mittig gezeigt."""
        self._selected = (gi, node_id) if node_id is not None else None
        if node_id is not None:
            self._expanded.add(gi)
        self._render()
        self._ensure_selected_visible()

    def _ensure_selected_visible(self) -> None:
        if self._selected is None or self._selected[1] is None:
            return
        bar = self.verticalScrollBar()
        pos = bar.value()
        self.scrollToAnchor("sel")             # setzt den Zug an den oberen Rand …
        top = bar.value()
        view_h = self.viewport().height()
        line = self.fontMetrics().lineSpacing() * 2
        if pos <= top <= pos + view_h - line:
            bar.setValue(pos)                   # … war aber schon sichtbar: nicht springen
        else:
            bar.setValue(max(0, top - view_h // 2))

    def selected_node_id(self):
        return self._selected[1] if self._selected else None

    # ---------- Klicks ----------
    def activate_group(self, gi: int) -> None:
        if gi in self._expanded:
            self._expanded.discard(gi)
        else:
            self._expanded.add(gi)
        self._selected = (gi, None)
        self._render()
        self.groupActivated.emit(self._groups[gi])

    def activate_move(self, gi: int, node_id: str) -> None:
        n = self._nodes.get((gi, node_id))
        if n is None:
            return
        self._expanded.add(gi)
        self._selected = (gi, node_id)
        self._render()
        self.moveActivated.emit(self._groups[gi], n)

    def _on_anchor(self, url: QtCore.QUrl) -> None:
        kind, _, rest = url.toString().partition(":")
        if kind == "grp":
            self.activate_group(int(rest))
        elif kind == "train":
            self.trainRequested.emit(self._groups[int(rest)])
        elif kind == "mv":
            gi, _, nid = rest.partition(":")
            self.activate_move(int(gi), nid)

    # ---------- Darstellung ----------
    def _render(self) -> None:
        bar = self.verticalScrollBar()
        pos = bar.value()
        c = self._colors
        parts = [f"<style>a{{text-decoration:none;color:{c['text']};}} a.own{{font-weight:bold;}} "
                 f"a.head{{color:{c['accent']};font-weight:bold;}} "
                 f"a.go{{color:{c['accent']};font-weight:bold;}} .meta{{color:{c['muted']};}} "
                 f".fork{{color:{c['muted']};}} .gap{{color:{c['bad']};font-weight:bold;}} "
                 f".cmt{{color:{c['muted']};font-style:italic;}}</style>"]
        for gi, g in enumerate(self._groups):
            if not self._show_heads:
                for seg in outline_segments(g["nodes"]):
                    self._render_segment(parts, gi, seg, 0, False)
                continue
            open_ = gi in self._expanded
            name = html.escape(g.get("name") or t("ohne Namen", "unnamed"))
            n = g.get("lines", 0)
            lw = t("Linie", "line") if n == 1 else t("Linien", "lines")
            meta = f"{n} {lw}" + (f" · ⚠ {g['gaps']}" if g.get("gaps") else "")
            label = f'{"▾" if open_ else "▸"}&nbsp;{name}'
            if self._selected == (gi, None):
                # Markierung direkt am Element (Klassen-Kombinationen setzt Qt nicht zuverlässig um):
                # helle Hinterlegung, Schrift bleibt in Textfarbe -> Name immer lesbar
                label = (f'<span style="background-color:{c["sel"]}; color:{c["text"]}; font-weight:bold;">'
                         f'&nbsp;{label}&nbsp;</span>')
            parts.append(
                f'<p style="margin:{8 if gi else 2}px 0 2px 0;"><a class="head" href="grp:{gi}">'
                f'{label}</a>&nbsp;&nbsp;<span class="meta">{meta}</span>'
                f'&nbsp;&nbsp;&nbsp;<a class="go" href="train:{gi}">▶&nbsp;{t("üben", "train")}</a></p>')
            if open_:
                for seg in outline_segments(g["nodes"]):
                    self._render_segment(parts, gi, seg, 1, False)
        self.setHtml("".join(parts))
        bar.setValue(pos)

    def _render_segment(self, parts: list, gi: int, seg: dict, depth: int, is_branch: bool) -> None:
        c = self._colors
        indent = INDENT_PX * min(depth, MAX_INDENT)
        pieces = []
        if is_branch:
            pieces.append('<span class="fork">⎇</span>&nbsp;')
        comments = []
        for i, m in enumerate(seg["moves"]):
            txt = html.escape(self._germ(book_move_text(m, i == 0)))
            cls = "own" if m.get("is_user_move") else ""
            shown = txt
            if self._selected == (gi, m["node_id"]):
                weight = "bold" if m.get("is_user_move") else "normal"
                shown = (f'<span style="background-color:{c["accent"]}; '
                         f'color:{c.get("on_accent", "#ffffff")}; '
                         f'font-weight:{weight};">&nbsp;{txt}&nbsp;</span>')
            mark = '<a name="sel"></a>' if self._selected == (gi, m["node_id"]) else ""
            pieces.append(f'{mark}<a class="{cls}" href="mv:{gi}:{m["node_id"]}">{shown}</a>')
            if m.get("is_gap"):
                # ⚠ kommt aus einer Ersatzschrift mit großer Zeilenhöhe — kleiner gesetzt,
                # sonst steht unter dieser Zeile ein sichtbarer Leerraum
                warn = f'<span style="font-size:{max(7, round(self.font().pointSizeF() * 0.7))}pt;">⚠</span>'
                pieces.append(f'&nbsp;<span class="gap">{warn}&nbsp;{t("Lücke", "gap")}</span>')
            if len(m["children"]) > 1 and i == len(seg["moves"]) - 1:
                pieces.append('&nbsp;<span class="fork">⎇</span>')
            cmt = clean_comment_text(m.get("comment") or "")   # [%csl]/[%cal]-Codes raus
            if cmt:
                short = cmt if len(cmt) <= 140 else cmt[:137] + "…"
                comments.append(f"{txt}: {html.escape(short)}")
        parts.append(f'<p style="margin:1px 0 1px {indent}px; line-height:150%;">{" ".join(pieces)}</p>')
        for cm in comments:
            parts.append(f'<p class="cmt" style="margin:0 0 2px {indent + 14}px;"><span class="cmt">{cm}</span></p>')
        for b in seg["branches"]:
            self._render_segment(parts, gi, b, depth + 1, True)

    def plain_text_all(self) -> str:
        """Gesamter Text mit allen Varianten aufgeklappt (für Tests)."""
        keep = set(self._expanded)
        self._expanded = set(range(len(self._groups)))
        self._render()
        txt = self.toPlainText()
        self._expanded = keep
        self._render()
        return txt
