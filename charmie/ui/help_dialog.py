# -*- coding: utf-8 -*-
import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from charmie.engine.profile import active_profile
from charmie.themes import theme_qcolor


class HelpDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Ayuda")
        self.resize(1120, 680)
        self.setMinimumSize(920, 560)
        self.setStyleSheet("""
            QDialog { background: #17191D; }
            QFrame#HelpHeader {
                background: #20242A;
                border-bottom: 1px solid #303640;
            }
            QFrame#HelpPanel {
                background: #1E2228;
                border: 1px solid #303640;
                border-radius: 6px;
            }
            QLabel#HelpTitle {
                color: #F2F5F8;
                font-family: Segoe UI;
                font-size: 14pt;
                font-weight: 700;
            }
            QLabel#HelpSubtitle, QLabel#HelpMeta {
                color: #9AA4B2;
                font-family: Segoe UI;
                font-size: 9pt;
            }
            QLabel#HelpSectionTitle {
                color: #DDE6EE;
                font-family: Segoe UI;
                font-size: 10pt;
                font-weight: 700;
            }
            QTabWidget::pane {
                background: #17191D;
                border: 0;
            }
            QTabBar::tab {
                background: transparent;
                color: #98A2AD;
                padding: 10px 18px;
                border: 0;
                font-family: Segoe UI;
                font-size: 9pt;
            }
            QTabBar::tab:selected {
                color: #48D6C8;
                border-bottom: 2px solid #48D6C8;
            }
            QTableWidget#ProcessTable {
                background: #1E2228;
                border: 0;
                gridline-color: transparent;
                color: #DDE6EE;
                selection-background-color: #263A4F;
                selection-color: #F7FAFC;
                alternate-background-color: #202832;
                outline: 0;
                font-family: Segoe UI;
                font-size: 9pt;
            }
            QTableWidget#ProcessTable::item {
                border-bottom: 1px solid #2A3038;
                padding: 10px 12px;
            }
            QTableWidget#ProcessTable::item:selected {
                background: #263A4F;
                color: #F7FAFC;
            }
            QHeaderView::section {
                background: #242A32;
                color: #AAB4C0;
                border: 0;
                border-bottom: 1px solid #303640;
                padding: 8px 12px;
                font-family: Segoe UI;
                font-size: 8pt;
                font-weight: 700;
            }
            QTextEdit#ProcessDetails {
                background: #1A1D22;
                color: #DDE6EE;
                border: 0;
                padding: 0;
                selection-background-color: #264F78;
                font-family: Segoe UI;
                font-size: 10pt;
            }
            QSplitter::handle { background: #17191D; width: 10px; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("HelpHeader")
        hl = QVBoxLayout(header)
        hl.setContentsMargins(18, 14, 18, 12)
        hl.setSpacing(4)
        title = QLabel("Ayuda")
        title.setObjectName("HelpTitle")
        subtitle = QLabel(active_profile().text("help_processes_subtitle"))
        subtitle.setObjectName("HelpSubtitle")
        hl.addWidget(title)
        hl.addWidget(subtitle)
        layout.addWidget(header)

        tabs = QTabWidget()
        layout.addWidget(tabs, 1)

        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(14, 14, 14, 14)
        page_layout.setSpacing(12)

        processes = list(active_profile().automatic_processes)

        summary = QFrame()
        summary.setObjectName("HelpPanel")
        summary_layout = QHBoxLayout(summary)
        summary_layout.setContentsMargins(14, 10, 14, 10)
        summary_layout.setSpacing(12)
        summary_title = QLabel("Procesos automáticos")
        summary_title.setObjectName("HelpSectionTitle")
        summary_meta = QLabel(f"{len(processes)} procesos documentados")
        summary_meta.setObjectName("HelpMeta")
        summary_layout.addWidget(summary_title)
        summary_layout.addStretch(1)
        summary_layout.addWidget(summary_meta)
        page_layout.addWidget(summary)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        page_layout.addWidget(splitter, 1)

        list_panel = QFrame()
        list_panel.setObjectName("HelpPanel")
        list_layout = QVBoxLayout(list_panel)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(0)

        table = QTableWidget(len(processes), 1)
        table.setObjectName("ProcessTable")
        table.setHorizontalHeaderLabels(["Proceso"])
        table.verticalHeader().setVisible(False)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setSelectionMode(QTableWidget.SingleSelection)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.setWordWrap(True)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        table.setVerticalScrollMode(QTableWidget.ScrollPerPixel)
        table.horizontalHeader().setStretchLastSection(True)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        table.horizontalHeader().setMinimumSectionSize(150)
        table.verticalHeader().setDefaultSectionSize(58)
        for row, proc in enumerate(processes):
            name = proc.get("name", "")
            item = QTableWidgetItem(name)
            item.setToolTip(name)
            item.setForeground(theme_qcolor("#D4D4D4"))
            item.setTextAlignment(Qt.AlignVCenter | Qt.AlignLeft)
            table.setItem(row, 0, item)
        list_layout.addWidget(table)
        splitter.addWidget(list_panel)

        detail_panel = QFrame()
        detail_panel.setObjectName("HelpPanel")
        detail_layout = QVBoxLayout(detail_panel)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.setSpacing(0)
        detail_header = QFrame()
        detail_header.setStyleSheet("background: #242A32; border-top-left-radius: 6px; border-top-right-radius: 6px;")
        detail_header_layout = QVBoxLayout(detail_header)
        detail_header_layout.setContentsMargins(14, 10, 14, 8)
        detail_header_layout.setSpacing(2)
        detail_title = QLabel("Detalle del proceso")
        detail_title.setObjectName("HelpSectionTitle")
        detail_hint = QLabel("Selecciona un proceso para consultar eventos, frecuencia, evidencia y comportamiento.")
        detail_hint.setObjectName("HelpMeta")
        detail_header_layout.addWidget(detail_title)
        detail_header_layout.addWidget(detail_hint)
        detail_layout.addWidget(detail_header)
        details = QTextEdit()
        details.setObjectName("ProcessDetails")
        details.setReadOnly(True)
        details.setFrameShape(QFrame.NoFrame)
        details.setViewportMargins(18, 10, 10, 10)
        details.document().setDocumentMargin(18)
        details.setHtml(self._details_html(processes[0]) if processes else "<p>No hay procesos documentados.</p>")
        detail_layout.addWidget(details, 1)
        splitter.addWidget(detail_panel)
        splitter.setSizes([330, 770])

        def show_details():
            selected = table.selectionModel().selectedRows()
            if not selected:
                return
            row = selected[0].row()
            if 0 <= row < len(processes):
                details.setHtml(self._details_html(processes[row]))

        table.selectionModel().selectionChanged.connect(lambda *_: show_details())
        if processes:
            table.selectRow(0)
        tabs.addTab(page, "Procesos automáticos")

    def _details_html(self, proc):
        def esc(value):
            return html.escape(str(value or ""))

        def section(title, body):
            return f"""
                <div class="section">
                    <div class="section-title">{esc(title)}</div>
                    <div class="section-body">{body}</div>
                </div>
            """

        events = proc.get("events") or []
        event_html = (
            "".join(f"<span class='chip'>{esc(item)}</span>" for item in events)
            if events else "<span class='muted'>No documentado.</span>"
        )

        notes = proc.get("details") or []
        notes_html = ""
        if notes:
            notes_html = section(
                "Notas",
                "<ul>" + "".join(f"<li>{esc(item)}</li>" for item in notes) + "</ul>",
            )

        return f"""
        <!doctype html>
        <html>
        <head>
        <style>
            body {{
                margin: 0;
                padding: 0;
                background: #1A1D22;
                color: #DDE6EE;
                font-family: "Segoe UI", sans-serif;
                font-size: 10pt;
                line-height: 1.38;
            }}
            h1 {{
                margin: 0 0 14px 0;
                color: #F7FAFC;
                font-size: 18pt;
                font-weight: 700;
            }}
            .section {{
                margin-top: 16px;
                padding-top: 13px;
                border-top: 1px solid #2D3440;
            }}
            .section:first-of-type {{
                border-top: 0;
                padding-top: 0;
            }}
            .section-title {{
                margin-bottom: 7px;
                color: #48D6C8;
                font-size: 8.5pt;
                font-weight: 700;
                letter-spacing: 0.7px;
                text-transform: uppercase;
            }}
            .section-body {{
                color: #DDE6EE;
                margin-left: 18px;
            }}
            .muted {{
                color: #9AA4B2;
            }}
            .chip {{
                display: inline-block;
                margin: 0 6px 6px 0;
                padding: 4px 8px;
                color: #DDE6EE;
                background: #222A33;
                border: 1px solid #34404D;
                border-radius: 4px;
                font-weight: 500;
            }}
            .frequency {{
                color: #DDE6EE;
                font-weight: 500;
            }}
            .evidence {{
                color: #B8C7D6;
                font-family: Consolas, "Segoe UI", monospace;
                font-size: 9pt;
                line-height: 1.45;
            }}
            ul {{
                margin: 4px 0 0 22px;
                padding: 0;
            }}
            li {{
                margin-bottom: 5px;
            }}
        </style>
        </head>
        <body>
            <h1>{esc(proc.get("name", ""))}</h1>
            {section("Eventos", event_html)}
            {section("Frecuencia", f"<div class='frequency'>{esc(proc.get('frequency', '') or 'No documentada.')}</div>")}
            {section("Evidencia", f"<div class='evidence'>{esc(proc.get('evidence', '') or 'No documentada.')}</div>")}
            {section("Qué hace", esc(proc.get("purpose", "")))}
            {notes_html}
        </body>
        </html>
        """


