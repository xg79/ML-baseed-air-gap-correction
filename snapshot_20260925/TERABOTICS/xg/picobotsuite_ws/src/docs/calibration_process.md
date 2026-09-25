## Calibration Process flow 

```mermaid
   graph LR
      subgraph F/T Calibration
        rec_data["Record F/T data"] --> |/netft_data|record_manually["Record Manually, F/T values in diff. poses"]
        record_manually --> Calculate["Calculate Mass and COM"]
        Calculate --> |put mass and com value|gc["Gravity Compensation Code"]
      end
     subgraph if_camera_relocated 
             hec["Hand-eye Calibration"] --> im["May use iiwa_moveit"]
             im --> Camera_calibration_transformation
             Camera_calibration_transformation --> eih["eye_in_hand node"]
       end

      subgraph kuka_calib["KUKA Kinematic and Dynamic Calibration"]
       npc[New PicoBot Probe] --> id["iiwa_ros"]
       npc -->|tool transformation & Safety table| KUKA_Sunrise
       SmartPad --> |load calculation| KUKA_Sunrise
       iiwa_ros --> PicoBot
       KUKA_Sunrise --> PicoBot
      end     
    
```
