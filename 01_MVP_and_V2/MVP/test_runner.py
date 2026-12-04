"""
Automated Execution & Validation Test Suite for BotRanch MVP
---------------------------------------------------------------------
Tests:
1. Kinematics Mathematical Correctness
2. BotRanch Tensor Pack Serialization
3. Pipeline Performance & Latency Benchmark
"""

import os
import sys
import json
import time
import math
import unittest

# Import the MVP module
from blender_robot_mvp import RobotArm3DOF, BotRanchBatchBufferManager, run_synthetic_data_generation

class TestBotRanchMVP(unittest.TestCase):

    def setUp(self):
        self.robot = RobotArm3DOF(link_lengths=[1.0, 0.8, 0.6])
        self.buffer_mgr = BotRanchBatchBufferManager(buffer_size_mb=2048)

    def test_01_forward_kinematics_origin(self):
        """Test zero-angle pose"""
        pos = self.robot.forward_kinematics(0.0, 0.0, 0.0)
        self.assertEqual(pos["joint_0"], [0.0, 0.0, 0.0])
        self.assertEqual(pos["joint_1"], [0.0, 0.0, 1.0])
        # At zero angles, arm points straight up along Z axis
        self.assertAlmostEqual(pos["end_effector"][2], 1.0 + 0.8 + 0.6, places=4)

    def test_02_botranch_tensor_pack_padding(self):
        """Test MB-level Tensor Pack packaging for RDMA aggregation"""
        angles = [0.1, 0.2, 0.3]
        coords = self.robot.forward_kinematics(*angles)
        pack = self.buffer_mgr.pack_tensor_batch(0, angles, coords)
        
        self.assertGreaterEqual(pack["pack_size_bytes"], 1024 * 1024)
        self.assertEqual(pack["header"]["frame_id"], 0)
        self.assertEqual(len(pack["header"]["joints_rad"]), 3)

    def test_03_pipeline_generation_throughput(self):
        """Test 100-frame synthetic trajectory generation pipeline"""
        num_frames = 100
        start = time.time()
        dataset = run_synthetic_data_generation(num_frames=num_frames, batch_size=8)
        elapsed = time.time() - start
        
        self.assertEqual(len(dataset), num_frames)
        self.assertLess(elapsed, 5.0)  # Must complete within 5s
        print(f"\n[BENCHMARK] Pipeline Throughput: {num_frames / elapsed:.2f} Frames/Sec")

if __name__ == "__main__":
    print("==========================================================")
    print(" RUNNING AUTOMATED SUITE FOR BOTRANCH MVP ")
    print("==========================================================")
    suite = unittest.TestLoader().loadTestsFromTestCase(TestBotRanchMVP)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    
    if result.wasSuccessful():
        print("\n[RESULT] ALL TESTS PASSED SUCCESSFULLY!")
        sys.exit(0)
    else:
        print("\n[RESULT] TEST SUITE FAILED!")
        sys.exit(1)
