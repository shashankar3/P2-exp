from dataclasses import dataclass, field
from typing import Optional

from common_model.models.machine_state import MachineState


@dataclass
class OperationalState:





    machine_state: MachineState = field(
        default=MachineState.IDLE
    )





    current_job_id: Optional[int] = None





    current_worker_id: Optional[str] = None





    queue_length: int = 0





    simulation_time: float = 0.0





    machine_failed: bool = False





    def reset(self):


        self.machine_state = MachineState.IDLE

        self.current_job_id = None

        self.current_worker_id = None

        self.queue_length = 0

        self.simulation_time = 0.0

        self.machine_failed = False





    def set_worker(
        self,
        worker_id: Optional[str],
    ):


        if worker_id is None:
            self.current_worker_id = None
            return

        self.current_worker_id = str(worker_id)



    def get_worker(
        self,
    ) -> Optional[str]:


        return self.current_worker_id





    def __str__(self):


        return (
            "\n========== Operational State ==========\n"
            f"Machine State  : {self.machine_state.value}\n"
            f"Current Job    : {self.current_job_id}\n"
            f"Current Worker : {self.current_worker_id}\n"
            f"Queue Length   : {self.queue_length}\n"
            f"Machine Failed : {self.machine_failed}\n"
            f"Simulation Time: {self.simulation_time:.2f}\n"
            "=======================================\n"
        )