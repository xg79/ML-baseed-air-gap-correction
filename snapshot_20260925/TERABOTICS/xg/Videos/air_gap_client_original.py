"""
Example Title: M30XY_pythonnet.py
Example Date of Creation(YYYY-MM-DD) 2023-08-23
Example Date of Last Modification on Github
Version of Python: 3.9
Version of the Thorlabs SDK used: 1.14.44
==================
Example Description
Using the .NET Dlls
Example runs the M30XY stage, this uses the Benchtop not integrated stage DLLs
"""

import os
import numpy as np
import socket, struct, sys, time, os, cv2, requests, json
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from tempfile import mkdtemp
import os.path as path
import matplotlib.cm as cm
import calendar,time
import traceback
from sklearn.cluster import DBSCAN
from flask import Flask, jsonify



class THz_processing:
    def __init__(self,x):
        self.x = x
        time, reference, raw_waveform, coords = self.read_npz_image2()
        print(coords)
        print("-------coords----------")
        print(time)
        print("-------time----------")
        print(raw_waveform)
        print("--------raw---------")
        print(reference)
        print("-------reference----------")
        self.coords = coords
        self.raw_waveform = raw_waveform
        self.reference = reference
        self.time = time
        self.file_name = x
        self.make_impulses()
        self.confidence_array = self.classify_waveform_both()
        centroid, largest_cluster = self.air_gap_checker()
        self.largest_cluster = largest_cluster
        self.air_gap_centroid = centroid
        
    def read_npz_image2(self):
        data = np.load(self.x)
        wf = data['wfs']
        ref = data['ref_start']
        coords = data['coords']
        t=data['time']
        return t,ref,wf.T,coords
    
    def make_impulses(self):     
        output_data=[]
        for i in range(len(self.raw_waveform[0,:])):
            output_data.append(process(self.raw_waveform[:,i],self.reference,self.time))
        self.output_data = output_data
        amp_map = np.zeros(( len(output_data[0].imp_fd_limited),len(output_data)))
        phase_map = np.zeros(( len(output_data[0].imp_fd_limited),len(output_data)))
        for i in range(len(output_data)):
            amp_map[:,i] = np.abs(output_data[i].imp_fd_limited)
            phase_map[:,i] = np.angle(output_data[i].imp_fd_limited)
        self.phase_map = phase_map
        self.amp_map = amp_map

    def classify_waveform_both(self):
        base_threshold=-1.5
        color_confidence = []
        for i in range(len(self.output_data)):
            sample_waveform_phase = self.phase_map[:,i]
            sample_waveform_amp = self.amp_map[:,i]
            amp_air = np.ones_like(len(sample_waveform_phase))
            phase_air = np.zeros_like(len(sample_waveform_phase))
            rmse_amp = np.log( np.sqrt(np.mean((sample_waveform_amp - amp_air) ** 2)))
            rmse_phase = np.log( np.sqrt(np.mean((sample_waveform_phase - phase_air) ** 2)))
            # Classification
            if (rmse_amp) > base_threshold and (rmse_phase) > base_threshold:
                # return "no  air"
                c_confidence = 'g'
            else:
                # return "air"
                c_confidence = 'r'
            color_confidence.append(c_confidence)
        return np.array(color_confidence)
    
    def air_gap_checker(self):

        # 1) Extract air points
        air_mask = self.confidence_array == 'r'
        xy_coords = self.coords
        air_points = xy_coords[air_mask]
        if len(air_points) == 0:
            return None, None  # no air detected
        else:
            # 2) Estimate perimeter spacing to choose DBSCAN eps
            diffs = np.linalg.norm(np.diff(xy_coords, axis=0), axis=1)
            nonzero_diffs = diffs[diffs > 1e-6]
            if len(nonzero_diffs) == 0:
                spacing = 1.0
                print("No non-zero coordinate spacing; using fallback spacing = 1.0 mm")
            else:
                spacing = np.median(nonzero_diffs)         # robust spacing
            print(spacing)
            eps = max(spacing * 3, 1e-6)                # DBSCAN radius
        
            # 3) Cluster air points
            labels = DBSCAN(eps=eps, min_samples=2).fit(air_points).labels_
        
            # remove noise
            valid_labels = [l for l in set(labels) if l != -1]
            if not valid_labels:
                # all isolated points → treat individually
                centroid = air_points.mean(axis=0)
                return centroid, air_points
    ##        clusters = {}
    ##        for pt, lab in zip(air_points,labels):
    ##            if lab == -1:
    ##                continue
    ##            clusters.setdefault(lab,[]).append(pt)
        
            # 4) Find largest cluster
            clusters = {l: air_points[labels == l] for l in valid_labels}
    ##        clusters = {k: np.array(v) for k,v in clusters.items()}
            largest_label = max(clusters, key=lambda l: len(clusters[l]))
    ##        largest_label = max(clusters, key=lambda l: len(clusters[l]))
            largest_cluster = clusters[largest_label]
        
            # 5) Compute centroid (center of largest air region)
            centroid = largest_cluster.mean(axis=0)
    
            return centroid, largest_cluster

class process:
    def __init__(self, raw_waveform, reference, time):
        
        self.time = time
        self.sam_1st_td = raw_waveform[:len(raw_waveform)//2]
        self.sam_2nd_td = raw_waveform[len(raw_waveform)//2:]
        self.ref_1st_td = reference[:len(reference)//2]
        self.ref_2nd_td = reference[len(reference)//2:]
        
        freq_low=0.1
        freq_up=1.0
        fft_length = len(raw_waveform)//2        
        freq = np.fft.rfftfreq(fft_length,time[1] - time[0])
        
        L=1/(freq_low*np.pi)
        H=1/(freq_up*np.pi)
        tmax=1/(freq[1]-freq[0]);
        Dbl_filter=(np.exp(-(H*np.pi)**2*freq**2)-np.exp(-(L*np.pi)**2*freq**2))*np.exp(1j*tmax*freq*np.pi);
        
        self.freq = freq
        self.sam_1st_fd = np.fft.rfft(self.sam_1st_td,fft_length)
        self.sam_2nd_fd = np.fft.rfft(self.sam_2nd_td,fft_length)
        self.ref_1st_fd = np.fft.rfft(self.ref_1st_td,fft_length)
        self.ref_2nd_fd = np.fft.rfft(self.ref_2nd_td,fft_length)
        self.M_corr_sam = self.sam_2nd_fd/self.sam_1st_fd
        self.M_corr_ref = self.ref_2nd_fd/self.ref_1st_fd
        self.imp_fd = self.M_corr_sam /self.M_corr_ref
        self.imp_fd_limited = self.imp_fd[(freq > freq_low) & (freq<freq_up)]
        
        

def generate_grid_coords_2(xin, xend, yin, dy, yend):  
    y = np.arange(yin, yend+dy, dy)
    y[-1] = yend
    x = np.empty(y.shape)
    x[::2] = xin
    x[1::2] = xend
    out_coords = np.array([x,y])
    out_coords = np.transpose(out_coords)
    return out_coords

def generate_grid_coords_check(R): 
    x = [-R,-R,R,R,-R]
    y = [-R,R,R,-R,-R]    
    out_coords1 = np.array([x,y])
    out_coords1 = np.transpose(out_coords1)
    return out_coords1

 # client functions
 # # Replace with the IP of your Windows machine running the Flask server
SERVER_URL = "http://192.170.10.10:5000"


def init_devices():
    print("→ Initializing THz and stage devices ...")
    data = {
        "ip": "127.0.0.1",  # Must be localhost from the perspective of the Windows machine
        "port": 8001
    }
    try:
        r = requests.post(f"{SERVER_URL}/init", json=data, timeout=10)
        print("Initialization response:", r.status_code, r.text)
    except Exception as e:
        print("Initialization failed:", e)

def get_pulse():
    # print("→ Requesting pulse data ...")
    try:
        r = requests.get(f"{SERVER_URL}/pulse", timeout=10)
        # print("Pulse response:", r.status_code)
        if r.ok:
            pulse = np.array(r.json().get("pulse", []))
            # print(f"Number of pulse data points received: {len(pulse)}")
            return pulse
        else:
            print("Error message:", r.text)
    except Exception as e:
        print("Error while requesting pulse data:", e)

def get_time_axis():
    # print("→ Requesting time axis ...")
    try:
        r = requests.get(f"{SERVER_URL}/time_axis", timeout=5)
        print("Time axis response:", r.status_code)
        if r.ok:
            time_axis = r.json().get("time_axis", [])
            return time_axis
            # print(f"Number of time axis points received: {len(time_axis)}")
        else:
            print("Error message:", r.text)
    except Exception as e:
        print("Error while requesting time axis:", e)


def move_stage(x, y, timeout):
    # print(f"→ Moving stage to x={x}, y={y} ...")
    try:
        r = requests.post(
            f"{SERVER_URL}/move",
            json={"x": x, "y": y},
            timeout=timeout
        )
        # print("Move response:", r.status_code, r.text)
    except Exception as e:
        print("Move failed:", e)

def home_stage():
    print("→ Moving stage to home position (0, 0) ...")
    move_stage(0, 0, 10)

def get_position():
    # print("→ Getting current stage position ...")
    try:
        r = requests.get(f"{SERVER_URL}/position", timeout=5)
        print("Position response:", r.status_code, r.text)
        return(json.loads(r.text))
    except Exception as e:
        print("Failed to get position:", e)
           
from flask import Flask, jsonify


app = Flask(__name__)
@app.route("/main1", methods = ["GET"])

def main1():
    """The main entry point for the application"""
     
    # Parameters for measurement
    xin = -11
    xend = 11
    #dy = 1
    #xin = -8
    #xend = 8
    dy = 1
    yin = xin
    yend = xend
    # radius inside which to check for airgap
    R = 7
    measurement_time = 60
    gmt = time.gmtime()
    current_t = calendar.timegm(gmt)
    file_name = '/home/picobothz/Videos/test/tt'+'_'+str(current_t)

    print(file_name)
    
    try:
        
        print("===== Remote Control Test from Linux Client =====")

        init_devices()
        time.sleep(2)

        # print("\nHoming stage ...")      
        home_stage()

        # print("Homing stage complete") 
        # Initialise THz device
        
        # Record a ref pulse and also use for storage size of wfs; has to be at home position 
        pulse_ref = get_pulse()
        # print('\nReference recorded')

        # generate a coordinate parth
        coords = generate_grid_coords_2(xin, xend, yin, dy, yend)
        coords_check = generate_grid_coords_check(R)
    
        # os.system('start microsoft.windows.camera:')
        
        input("\nPress ENTER key to start air gap correction ")
        measurement_time_start = time.time()
        circle = plt.Circle((0, 0), 25/2, color='b', fill=False)
        plt.ion()
        figure, ax = plt.subplots()
        ax.add_patch(circle)
        # ax.scatter(coords[:,0],coords[:,1],marker='o')
        ax.scatter(-coords[:,1],coords[:,0],marker='o')
        plt.xlabel("X (mm)")
        plt.ylabel("Y (mm)")
        first_coord=True

        for i in range(0, len(coords_check)):
            # plot new movement coordinate
            ax.scatter(-coords_check[i,1],-coords_check[i,0],marker='o',color='r')
            ax.plot([-coords_check[i-1,1],-coords_check[i,1]],[-coords_check[i-1,0], -coords_check[i,0]],linestyle='--',linewidth = "0.2")
            
            # ax.scatter(coords_check[i,0],coords_check[i,1],marker='o',color='r')
            # ax.plot([coords_check[i-1,0],coords_check[i,0]],[coords_check[i-1,1], coords_check[i,1]],linestyle='--',linewidth = "0.2")
            # figure.canvas.draw()
            figure.canvas.flush_events()

            move_stage(float(coords_check[i,0]),float(coords_check[i,1]),0.1)

            # check if enough time has passes
            # wait so allow previous movement to complete
            # time.sleep(0.25)
            
            while True:
                    #record current position
                    pos_txt = get_position()
                    x0 = pos_txt["x"]   
                    y0 = pos_txt["y"]
                                    
                    # record THz pulse
                    pulse_single = get_pulse()
                    
                    #record current position
                    pos_txt = get_position()
                    x1 = pos_txt["x"]   
                    y1 = pos_txt["y"]
                    
                    # record coordinate position during THz measurement
                    pos = np.array([[(x0 + x1)/2, (y0 + y1)/2]])
                    pos_save = np.array([[-(y0 + y1)/2,-(x0 + x1)/2]])
                    if first_coord==True:
                        coord_array = pos_save
                        wf_array = [pulse_single]
                        first_coord=False
                    else:
                        coord_array = np.append(coord_array, pos_save , axis = 0)
                        wf_array = np.append(wf_array, [pulse_single], axis = 0 )

                    if pos[0,0] == coords_check[i,0] and pos[0,1] == coords_check[i,1]:
                        break
                      
        figure.canvas.draw()
        figure.canvas.flush_events()
        time_axis = get_time_axis()
        np.savez(file_name+'_checker', time=time_axis, coords=coord_array, wfs=wf_array, ref_start=pulse_ref)
        processed_square = THz_processing(file_name+'_checker.npz')
        largest_cluster = processed_square.largest_cluster
        air_gap_centroid = processed_square.air_gap_centroid
        air_gap_centroid = air_gap_centroid
        print("Air gap centroid = ",str(air_gap_centroid))

        measurement_time_end = time.time()
        
        print("Total measurement time = ", measurement_time_end - measurement_time_start)

        N_time = wf_array.shape[1]
        wf_cut = wf_array[:, int(N_time/2):].T # remove first pulse roughly
        wf_p2p = np.ptp(wf_cut, axis = 0) # peak to peak of second pulse
        x_plot = coord_array[:,0] # x coordinate array
        y_plot = coord_array[:,1] # y coordinate array
        # ax.tricontourf(x_plot,y_plot,wf_p2p)
        # figure.canvas.draw()
        # figure.canvas.flush_events()
        
        ax.scatter(x_plot,y_plot,c=processed_square.confidence_array)
        figure.canvas.draw()
        figure.canvas.flush_events()

        ax.scatter(largest_cluster[:,0],largest_cluster[:,1])
        figure.canvas.draw()
        figure.canvas.flush_events()
        
        ax.scatter(air_gap_centroid[0],air_gap_centroid[1],  c='black')
        figure.canvas.draw()
        figure.canvas.flush_events()

        
        
        ###################################################
        
        # Return to Home
        home_stage()

        return jsonify({ "x": -air_gap_centroid[1]/1000.0, "y": air_gap_centroid[0]/1000.0}) #original 
        #return jsonify({ "x": air_gap_centroid[0]/1000.0, "y": air_gap_centroid[1]/1000.0})
        
        
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500




if __name__ == "__main__":
    app.run(host = '0.0.0.0', port = 5000)
