There are a few observations that can be made about this project:

1. **Cluster setup** requires that the connection between each computer is at least **1 Gbit**.
2. It would be desirable to **test and record the connection speed** between each device.
3. It would also be useful to **measure the performance of each individual device**.
4. In summary, both **connection speed and performance data** should be available **before task distribution**.
5. The system should be designed so that **all effects available in Shotcut can also be processed in the cluster setup**.


This project is not fully developed yet. Currently, it only distributes the workload evenly based on the number of computers in the cluster.

As a result, the improvements are not exceptional — I have personally measured only about **10–20% improvement**.

If point **4** were implemented, real performance gains could be achieved.  
However, the total rendering time will never be reduced in direct proportion to the number of computers used.  
This is because files still need to be **sent to and retrieved from (number of computers in the cluster) – 1** machines.

This remains true even though everything is processed in **parallel**, as long as there are available threads on the **master computer**.
