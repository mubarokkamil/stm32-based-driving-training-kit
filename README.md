# STM32-Based Car Driving Training Kit for Smooth Accelerator, Brake, and Clutch Control

A low-cost driving trainer. A steering pot and three pedal pots are read by an **STM32F746G-DISCO** board, which streams them over USB serial to a **3D driving-lesson simulator** on the PC. The learner practises smooth steering, throttle and brake control without needing a real car.

> Microprocessor & Embedded Systems Lab project, Group 10, Dept. of EEE, Shahjalal University of Science and Technology (SUST), Sylhet.

![Simulator running with the STM32 rig](docs/images/simulator_running.png)

**Demo video:** [Watch on YouTube](https://youtu.be/EWa3XnomIJQ)

[![Watch the demo on YouTube](https://img.youtube.com/vi/EWa3XnomIJQ/0.jpg)](https://youtu.be/EWa3XnomIJQ)

## About the project

Learning to drive is costly and, for a beginner, a bit risky. This project is a **safe practice rig**: a steering wheel and three pedals (accelerator, brake, clutch) built with simple turning-knob sensors (potentiometers). A small **STM32 microcontroller board** reads them 100 times every second and sends the readings over a USB cable to a computer. On the computer, a **3D driving simulator** turns those readings into a car that steers, speeds up and brakes in a town with traffic lights and other cars, and an on-screen "examiner" marks mistakes and gives tips.

In short: **turn the wheel, press the pedals, and the car on the screen reacts.**

## Project journey

Our first plan, in the [project proposal](docs/Project_Proposal.pdf), was to measure pedal movement without contact. Each pedal would carry a neodymium magnet moving past a **49E linear Hall-effect sensor**, and the STM32 would read the sensor voltage to work out pedal position, speed and smoothness.

In practice the Hall sensors were **too sensitive**. A tiny change in the gap between magnet and sensor moved the reading a lot, so the values were hard to keep stable. We tested many times and tried different magnets, but we could not get it to run reliably.

So we switched to **potentiometers**. A pot gives a steady voltage for each pedal angle, which made calibration simple, and the rig worked. Instead of the planned mobile app, the readings drive a 3D driving simulator on the PC, so the learner sees the result straight away. That is the system in this repository.

## Documents

- **[Project Proposal (PDF)](docs/Project_Proposal.pdf)**: our original plan (Hall-effect sensors), submitted before we changed to potentiometers.
- **[Project Report (PDF)](docs/Project_Report.pdf)**: the idea, parts, wiring, how it works, problems we solved and future work, in plain language.
- **[User Manual: STM32 (PDF)](docs/User_Manual.pdf)**: step-by-step guide to wire the rig, upload the firmware, run the simulator, calibrate and troubleshoot.
- **[User Manual: Arduino Nano (PDF)](arduino_nano/User_Manual_Arduino_Nano.pdf)**: the same step-by-step guide for the Arduino Nano version.

## Repository contents

- `firmware/`: STM32F746G-DISCO Arduino sketches (the final rig)
- `arduino_nano/`: Arduino Nano version used for early testing and pedal calibration
- `simulator/`: the Python 3D driving-lesson simulator
- `docs/`: project report and images
- Demo video: [YouTube](https://youtu.be/EWa3XnomIJQ)

## Team (Group 10)

- Mubarok Hossen Kamil
- Shadman Sakib
- Sreedoy Sarker
- Abu Bakar Siddik Sarker Munna

**Supervisor:** Md. Kabir Hasan, Lecturer, Department of Electrical and Electronic Engineering, Shahjalal University of Science and Technology, Sylhet.
