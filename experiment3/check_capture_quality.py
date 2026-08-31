#!/usr/bin/env python3

import numpy as np
from scipy.signal import spectrogram

IQ_FILE = "node2.iq"
TX_FILE = "node2_tx.csv"

FS = 2_000_000          # RTL-SDR sample rate
BLOCK = 16384

iq = np.fromfile(IQ_FILE, dtype=np.uint8)

if len(iq) % 2:
    iq = iq[:-1]

iq = iq.reshape(-1,2)

samples = (iq[:,0]-127.5) + 1j*(iq[:,1]-127.5)
    
print("="*60)
print("EH-CLAP Capture Quality Check")
print("="*60)

# ---------------------------------------------------
# POWER
# ---------------------------------------------------

power = np.abs(samples)**2

noise_floor = np.percentile(power,20)

bursts = power > (noise_floor*5)

burst_power = power[bursts]

if len(burst_power)==0:
    print("No bursts detected.")
    exit()

snr = 10*np.log10(burst_power/noise_floor)

print(f"Mean SNR   : {snr.mean():.2f} dB")
print(f"Median SNR : {np.median(snr):.2f} dB")
print(f"Max SNR    : {snr.max():.2f} dB")

# ---------------------------------------------------
# Occupied bandwidth
# ---------------------------------------------------

f,t,S = spectrogram(
    samples,
    fs=FS,
    nperseg=1024,
    noverlap=512,
    return_onesided=False
)

spec = np.mean(np.abs(S),axis=1)

threshold = spec.max()*0.10

occupied = np.where(spec>threshold)[0]

bw = (occupied.max()-occupied.min())*(FS/len(spec))

print(f"Occupied BW : {bw/1000:.1f} kHz")

# ---------------------------------------------------
# TX CSV
# ---------------------------------------------------

rows = sum(1 for _ in open(TX_FILE))

print(f"TX CSV Rows : {rows}")

print("="*60)

print("\nVerdict")

pass_flag = True

if np.median(snr)<20:
    print("❌ Median SNR too low")
    pass_flag=False

if snr.mean()<20:
    print("❌ Mean SNR too low")
    pass_flag=False

if snr.max()<30:
    print("❌ Max SNR too low")
    pass_flag=False

if bw>350000:
    print("❌ Occupied bandwidth too wide")
    pass_flag=False

if rows<100:
    print("❌ Too few transmitted packets")
    pass_flag=False

if pass_flag:
    print("✅ Capture suitable for Experiment 3")
else:
    print("❌ Capture NOT suitable")