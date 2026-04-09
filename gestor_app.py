#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# ==============================================================================
# MoodlePilot — Edición Gestor (Portable)
# Licencia: GNU Affero General Public License v3.0 (AGPL-3.0)
# 
# Este programa es software libre: usted puede redistribuirlo y/o modificarlo 
# bajo los términos de la Licencia Pública General GNU publicada por la 
# Fundación para el Software Libre, ya sea la versión 3 de la Licencia, o 
# (a su elección) cualquier versión posterior.
# 
# Este programa se distribuye con la esperanza de que sea útil, pero 
# SIN GARANTÍA ALGUNA; ni siquiera la garantía implícita MERCANTIL o 
# de APTITUD PARA UN PROPÓSITO DETERMINADO. 
# ==============================================================================

import sys
import os
import io
import json
import threading
import csv
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from tkinter.scrolledtext import ScrolledText

# Redirigir stdout para capturar los prints de MoodlePilot en la GUI
class PrintRedirector:
    def __init__(self, text_widget):
        self.text_widget = text_widget

    def write(self, text):
        self.text_widget.insert(tk.END, text)
        self.text_widget.see(tk.END)
        self.text_widget.update_idletasks()

    def flush(self):
        pass


class MoodleGestorApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("MoodlePilot - Panel de Gestor")
        self.geometry("850x700")
        self.config_file = Path("gestor_config.json")
        
        # Estilos
        style = ttk.Style()
        style.theme_use('clam')
        
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(expand=True, fill='both', padx=10, pady=10)
        
        # Crear Pestañas
        self.tab_config = ttk.Frame(self.notebook)
        self.tab_duplicar = ttk.Frame(self.notebook)
        self.tab_matricular = ttk.Frame(self.notebook)
        self.tab_verificar = ttk.Frame(self.notebook)
        
        self.notebook.add(self.tab_config, text='⚙️ Configuración')
        self.notebook.add(self.tab_duplicar, text='📋 Duplicar Aulas')
        self.notebook.add(self.tab_matricular, text='📝 Matricular Alumnos')
        self.notebook.add(self.tab_verificar, text='🔍 Verificar Matrícula')
        
        self._build_config_tab()
        self._build_duplicar_tab()
        self._build_matricular_tab()
        self._build_verificar_tab()
        
        # Consola de salida unificada abajo
        console_frame = ttk.LabelFrame(self, text="Consola de Resultados")
        console_frame.pack(expand=False, fill='x', padx=10, pady=5)
        self.console_text = ScrolledText(console_frame, height=10, bg="black", fg="white", font=("Consolas", 9))
        self.console_text.pack(expand=True, fill='both', padx=5, pady=5)
        
        # Inyectar redirección de prints
        sys.stdout = PrintRedirector(self.console_text)
        
        self.cargar_configuracion()

    def _build_config_tab(self):
        frame = ttk.Frame(self.tab_config, padding=20)
        frame.pack(expand=True, fill='both')
        
        ttk.Label(frame, text="Credenciales de Acceso a Moodle", font=("Arial", 14, "bold")).pack(anchor='w', pady=(0, 15))
        
        ttk.Label(frame, text="URL del Moodle (ej: https://moodle.miinstitucion.edu):").pack(anchor='w')
        self.url_entry = ttk.Entry(frame, width=50)
        self.url_entry.pack(anchor='w', pady=(0, 10))
        
        ttk.Label(frame, text="Usuario Gestor:").pack(anchor='w')
        self.user_entry = ttk.Entry(frame, width=50)
        self.user_entry.pack(anchor='w', pady=(0, 10))
        
        ttk.Label(frame, text="Contraseña:").pack(anchor='w')
        self.pass_entry = ttk.Entry(frame, show="*", width=50)
        self.pass_entry.pack(anchor='w', pady=(0, 20))
        
        ttk.Button(frame, text="💾 Guardar Configuración", command=self.guardar_configuracion).pack(anchor='w')
        
        ttk.Label(frame, text="\nNota: Al guardar, la aplicación utilizará estas credenciales para todas las automatizaciones.", foreground="gray").pack(anchor='w')

    def _build_duplicar_tab(self):
        frame = ttk.Frame(self.tab_duplicar, padding=15)
        frame.pack(expand=True, fill='both')
        
        lbl_frame = ttk.Frame(frame)
        lbl_frame.pack(fill='x')
        ttk.Label(lbl_frame, text="Pegar datos desde Excel o cargar CSV", font=("Arial", 12, "bold")).pack(side='left')
        ttk.Button(lbl_frame, text="📂 Cargar CSV", command=lambda: self.cargar_csv(self.txt_duplicar)).pack(side='right')
        ttk.Label(frame, text="Asegurate de incluir los encabezados en la primera fila: base, fullname, category, shortname").pack(anchor='w', pady=(0, 5))
        
        self.txt_duplicar = ScrolledText(frame, height=12)
        self.txt_duplicar.pack(expand=True, fill='both', pady=5)
        self.txt_duplicar.insert(tk.END, "base\tfullname\tcategory\tshortname\n")
        
        ttk.Button(frame, text="▶️ Iniciar Duplicación", command=lambda: self.run_thread(self.ejecutar_duplicar)).pack(pady=10)

    def _build_matricular_tab(self):
        frame = ttk.Frame(self.tab_matricular, padding=15)
        frame.pack(expand=True, fill='both')
        
        header = ttk.Frame(frame)
        header.pack(fill='x', pady=(0, 10))
        
        ttk.Label(header, text="Aula destino (Shortname):").pack(side='left', padx=(0, 5))
        self.entry_matricular_aula = ttk.Entry(header, width=30)
        self.entry_matricular_aula.pack(side='left', padx=(0, 15))
        
        ttk.Label(header, text="Rol:").pack(side='left', padx=(0, 5))
        self.combo_rol = ttk.Combobox(header, values=["Estudiante", "Profesor", "Profesor sin permiso de edición", "Gestor"])
        self.combo_rol.set("Estudiante")
        self.combo_rol.pack(side='left')
        
        lbl_frame = ttk.Frame(frame)
        lbl_frame.pack(fill='x')
        ttk.Label(lbl_frame, text="Pegar alumnos desde Excel o cargar CSV (Encabezados: dni, username, mail)", font=("Arial", 10, "bold")).pack(side='left')
        ttk.Button(lbl_frame, text="📂 Cargar CSV", command=lambda: self.cargar_csv(self.txt_matricular)).pack(side='right')
        self.txt_matricular = ScrolledText(frame, height=10)
        self.txt_matricular.pack(expand=True, fill='both', pady=5)
        self.txt_matricular.insert(tk.END, "dni\tusername\tmail\n")
        
        ttk.Button(frame, text="▶️ Iniciar Matriculación", command=lambda: self.run_thread(self.ejecutar_matricular)).pack(pady=10)

    def _build_verificar_tab(self):
        frame = ttk.Frame(self.tab_verificar, padding=15)
        frame.pack(expand=True, fill='both')
        
        header = ttk.Frame(frame)
        header.pack(fill='x', pady=(0, 10))
        ttk.Label(header, text="Aula a verificar (Shortname):").pack(side='left', padx=(0, 5))
        self.entry_verificar_aula = ttk.Entry(header, width=30)
        self.entry_verificar_aula.pack(side='left')
        
        lbl_frame = ttk.Frame(frame)
        lbl_frame.pack(fill='x')
        ttk.Label(lbl_frame, text="Pegar alumnos desde Excel o cargar CSV (Encabezados: dni, username, mail)", font=("Arial", 10, "bold")).pack(side='left')
        ttk.Button(lbl_frame, text="📂 Cargar CSV", command=lambda: self.cargar_csv(self.txt_verificar)).pack(side='right')
        self.txt_verificar = ScrolledText(frame, height=10)
        self.txt_verificar.pack(expand=True, fill='both', pady=5)
        self.txt_verificar.insert(tk.END, "dni\tusername\tmail\n")
        
        ttk.Button(frame, text="▶️ Iniciar Verificación", command=lambda: self.run_thread(self.ejecutar_verificar)).pack(pady=10)

    # --- LÓGICA CORE ---
    def guardar_configuracion(self):
        data = {
            "url": self.url_entry.get().strip(),
            "user": self.user_entry.get().strip(),
            "pass": self.pass_entry.get().strip()
        }
        with open(self.config_file, "w", encoding="utf-8") as f:
            json.dump(data, f)
        messagebox.showinfo("Guardado", "Configuración guardada localmente.")
        self.aplicar_settings(data)

    def cargar_configuracion(self):
        if self.config_file.exists():
            with open(self.config_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                self.url_entry.insert(0, data.get("url", ""))
                self.user_entry.insert(0, data.get("user", ""))
                self.pass_entry.insert(0, data.get("pass", ""))
                self.aplicar_settings(data)

    def aplicar_settings(self, data):
        """Inyecta las credenciales del Gestor en la configuración global de MoodlePilot"""
        from core.config import settings
        settings.moodle_url = data.get("url", "")
        settings.moodle_user = data.get("user", "")
        settings.moodle_password = data.get("pass", "")

    def cargar_csv(self, text_widget):
        """Abre un diálogo para seleccionar un CSV y carga su contenido en el widget de texto."""
        filepath = filedialog.askopenfilename(
            title="Seleccionar archivo CSV",
            filetypes=[("Archivos CSV", "*.csv"), ("Todos los archivos", "*.*")]
        )
        if not filepath:
            return
            
        try:
            with open(filepath, 'r', encoding='utf-8-sig') as f:
                sample = f.read(1024)
                f.seek(0)
                try:
                    dialect = csv.Sniffer().sniff(sample)
                except csv.Error:
                    dialect = csv.excel
                reader = csv.reader(f, dialect=dialect)
                tsv_lines = ["\t".join(row) for row in reader]
                
            text_widget.delete("1.0", tk.END)
            text_widget.insert(tk.END, "\n".join(tsv_lines) + "\n")
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo leer el archivo:\n{e}")

    def parse_tsv_to_dicts(self, tsv_string):
        """Convierte texto pegado de Excel (TSV) a lista de diccionarios"""
        f = io.StringIO(tsv_string.strip())
        reader = csv.DictReader(f, delimiter='\t')
        return [row for row in reader]
        
    def parse_tsv_to_csv_file(self, tsv_string, output_filename):
        """Convierte TSV a un archivo CSV real para funciones que exigen un path"""
        dicts = self.parse_tsv_to_dicts(tsv_string)
        if not dicts:
            return None
        
        Path("uploads").mkdir(exist_ok=True)
        path = f"uploads/{output_filename}"
        with open(path, 'w', newline='', encoding='utf-8-sig') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=dicts[0].keys())
            writer.writeheader()
            writer.writerows(dicts)
        return path

    def run_thread(self, target_func):
        self.console_text.insert(tk.END, "\n" + "="*50 + "\nIniciando proceso...\n")
        threading.Thread(target=target_func, daemon=True).start()

    # --- EJECUTORES ---
    def ejecutar_duplicar(self):
        raw_text = self.txt_duplicar.get("1.0", tk.END)
        try:
            rows = self.parse_tsv_to_dicts(raw_text)
            if not rows:
                print("ERROR: No hay datos para procesar.")
                return
                
            from automations.courses.duplicate import run_batch
            run_batch(rows=rows, dry_run=False, step=False)
            print("\nProceso de duplicación completado.")
        except Exception as e:
            print(f"ERROR Crítico: {e}")

    def ejecutar_matricular(self):
        curso = self.entry_matricular_aula.get().strip()
        rol = self.combo_rol.get().strip()
        raw_text = self.txt_matricular.get("1.0", tk.END)
        
        if not curso:
            print("ERROR: Debes ingresar el Shortname del aula destino.")
            return
            
        try:
            csv_path = self.parse_tsv_to_csv_file(raw_text, "temp_gestor_enroll.csv")
            if not csv_path:
                print("ERROR: No hay datos de alumnos para procesar.")
                return
                
            from automations.enrollments.bulk_enroll import run
            run(csv_path=csv_path, course_shortname=curso, role=rol, dry_run=False, step=False)
            print("\nProceso de matriculación completado.")
        except Exception as e:
            print(f"ERROR Crítico: {e}")

    def ejecutar_verificar(self):
        curso = self.entry_verificar_aula.get().strip()
        raw_text = self.txt_verificar.get("1.0", tk.END)
        
        if not curso:
            print("ERROR: Debes ingresar el Shortname del aula a verificar.")
            return
            
        try:
            csv_path = self.parse_tsv_to_csv_file(raw_text, "temp_gestor_verify.csv")
            if not csv_path:
                print("ERROR: No hay datos de alumnos para procesar.")
                return
                
            from automations.enrollments.verify import run
            run(course=curso, csv_path=csv_path)
            print("\nProceso de verificación completado.")
        except Exception as e:
            print(f"ERROR Crítico: {e}")


if __name__ == "__main__":
    app = MoodleGestorApp()
    app.mainloop()