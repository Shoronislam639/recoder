import sys
import numpy as np
import cv2
import pyautogui
import sounddevice as sd
import scipy.io.wavfile
import threading
import datetime
import os
import subprocess
from PyQt5.QtWidgets import (
    QApplication, QWidget, QPushButton, QVBoxLayout, QLabel, QMessageBox
)
from PyQt5.QtGui import QIcon
from PyQt5.QtCore import Qt
import mss
import time

recording = False
paused = False
has_audio_input = False

def check_audio_input():
    global has_audio_input
    try:
        devices = sd.query_devices()
        has_audio_input = any(dev.get('max_input_channels', 0) > 0 for dev in devices)
    except Exception:
        has_audio_input = False

def record_audio(filename, duration):
    if not has_audio_input:
        print("⚠️ No input audio device found. Skipping audio recording.")
        return
    print("🔊 Recording audio...")
    fs = 44100
    audio = sd.rec(int(duration * fs), samplerate=fs, channels=2)
    sd.wait()
    scipy.io.wavfile.write(filename, fs, audio)
    print("🎤 Audio saved!")

def record_screen_video(filename, stop_event, pause_event):
    fps = 20  # ব্যালেন্স ফ্রেমরেট (বেশি হলে ল্যাগ হতে পারে)
    screen_size = pyautogui.size()
    screen_size = (screen_size.width, screen_size.height)  # tuple format for OpenCV

    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(filename, fourcc, fps, screen_size)

    if not out.isOpened():
        print("❌ Error: VideoWriter failed to open.")
        return 0

    sct = mss.mss()

    print("🖥️ Recording screen...")
    start_time = datetime.datetime.now()

    prev_time = 0

    while not stop_event.is_set():
        if not pause_event.is_set():
            current_time = time.time()
            if (current_time - prev_time) >= 1/fps:
                prev_time = current_time

                img = sct.grab(sct.monitors[0])
                frame = np.array(img)
                frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)

                # মাউস কারসর অঙ্কন (লাল বৃত্ত)
                x, y = pyautogui.position()
                cv2.circle(frame, (x, y), 10, (0, 0, 255), -1)

                out.write(frame)
        else:
            cv2.waitKey(10)

    end_time = datetime.datetime.now()
    out.release()
    duration = (end_time - start_time).total_seconds()
    print(f"📽️ Screen recording done! Duration: {duration:.2f} seconds")
    return duration

class RecorderApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Screen Recorder")
        self.setGeometry(300, 300, 400, 250)
        self.setWindowFlags(Qt.WindowCloseButtonHint)
        layout = QVBoxLayout()

        self.label = QLabel("Status: Idle")
        layout.addWidget(self.label)

        self.start_btn = QPushButton("Start Recording")
        self.start_btn.setIcon(QIcon.fromTheme("media-record"))
        self.start_btn.clicked.connect(self.start_recording)
        layout.addWidget(self.start_btn)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setIcon(QIcon.fromTheme("media-playback-pause"))
        self.pause_btn.clicked.connect(self.pause_recording)
        self.pause_btn.setEnabled(False)
        layout.addWidget(self.pause_btn)

        self.resume_btn = QPushButton("Resume")
        self.resume_btn.setIcon(QIcon.fromTheme("media-playback-start"))
        self.resume_btn.clicked.connect(self.resume_recording)
        self.resume_btn.setEnabled(False)
        layout.addWidget(self.resume_btn)

        self.stop_btn = QPushButton("Stop Recording")
        self.stop_btn.setIcon(QIcon.fromTheme("media-playback-stop"))
        self.stop_btn.clicked.connect(self.stop_recording)
        self.stop_btn.setEnabled(False)
        layout.addWidget(self.stop_btn)

        self.setLayout(layout)
        check_audio_input()

    def start_recording(self):
        global recording, paused
        recording = True
        paused = False

        now = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

        desktop_path = os.path.join(os.path.expanduser("~"), "Desktop")
        self.video_file = os.path.join(desktop_path, f"screen_{now}.mp4")
        self.audio_file = os.path.join(desktop_path, f"audio_{now}.wav")
        self.output_file = os.path.join(desktop_path, f"recording_{now}_final.mp4")

        self.stop_event = threading.Event()
        self.pause_event = threading.Event()

        self.label.setText("🟢 Recording...")
        self.start_btn.setEnabled(False)
        self.pause_btn.setEnabled(True)
        self.stop_btn.setEnabled(True)
        self.resume_btn.setEnabled(False)

        self.video_thread = threading.Thread(target=self.run_video)
        self.video_thread.start()

    def run_video(self):
        try:
            self.duration = record_screen_video(
                self.video_file, self.stop_event, self.pause_event
            )
        except Exception as e:
            print("❌ Exception in recording thread:", e)
            self.duration = 0

    def pause_recording(self):
        self.pause_event.set()
        self.label.setText("⏸️ Paused")
        self.pause_btn.setEnabled(False)
        self.resume_btn.setEnabled(True)

    def resume_recording(self):
        self.pause_event.clear()
        self.label.setText("🟢 Recording...")
        self.resume_btn.setEnabled(False)
        self.pause_btn.setEnabled(True)

    def stop_recording(self):
        global recording
        recording = False
        self.label.setText("🔄 Finalizing...")

        self.stop_event.set()
        self.pause_btn.setEnabled(False)
        self.resume_btn.setEnabled(False)
        self.stop_btn.setEnabled(False)

        self.video_thread.join()

        if has_audio_input:
            audio_thread = threading.Thread(target=record_audio, args=(self.audio_file, self.duration))
            audio_thread.start()
            audio_thread.join()

        success = self.combine_audio_video()
        if success:
            self.label.setText(f"✅ Saved to Desktop:\n{self.output_file}")
            QMessageBox.information(self, "Done", f"Recording saved to:\n{self.output_file}")
        else:
            self.label.setText("❌ Failed to save recording.")
            QMessageBox.critical(self, "Error", "Failed to save the recording.\nCheck if ffmpeg is installed.")

        self.start_btn.setEnabled(True)

    def combine_audio_video(self):
        print("🎬 Combining video and audio...")

        if has_audio_input and os.path.exists(self.audio_file):
            cmd = [
                "ffmpeg", "-y",
                "-i", self.video_file,
                "-i", self.audio_file,
                "-c:v", "libx264",
                "-preset", "ultrafast",
                "-crf", "23",
                "-c:a", "aac",
                self.output_file
            ]
        else:
            cmd = [
                "ffmpeg", "-y",
                "-i", self.video_file,
                "-c:v", "libx264",
                "-preset", "ultrafast",
                "-crf", "23",
                self.output_file
            ]

        try:
            result = subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            print(result.stdout.decode())
            print(result.stderr.decode())
        except subprocess.CalledProcessError as e:
            print("❌ FFmpeg failed:", e)
            print(e.stderr.decode() if e.stderr else "")
            return False

        # clean up temp files
        for file in [self.video_file, self.audio_file]:
            if os.path.exists(file):
                os.remove(file)

        print("✅ Final video ready:", self.output_file)
        return True

if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = RecorderApp()
    win.show()
    sys.exit(app.exec_())
