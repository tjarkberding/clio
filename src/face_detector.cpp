#include <algorithm>
#include <chrono>
#include <csignal>
#include <cstdint>
#include <cstdlib>
#include <exception>
#include <fstream>
#include <iostream>
#include <string>

#include <opencv2/core.hpp>
#include <opencv2/imgproc.hpp>
#include <opencv2/videoio.hpp>

#include "mediapipe/tasks/c/vision/face_detector/face_detector.h"

namespace {

volatile std::sig_atomic_t stop_requested = 0;

void RequestStop(int signal_number) {
  stop_requested = 1;
  // A second signal terminates the process if the camera read hangs.
  std::signal(signal_number, SIG_DFL);
}

bool CheckStatus(MpStatus status, char* error_message) {
  if (status == kMpOk) {
    if (error_message != nullptr) {
      MpErrorFree(error_message);
    }
    return true;
  }

  std::cerr << "MediaPipe error";
  if (error_message != nullptr) {
    std::cerr << ": " << error_message;
    MpErrorFree(error_message);
  }
  std::cerr << '\n';
  return false;
}

bool IsCameraIndex(const std::string& value, int* index) {
  try {
    size_t parsed = 0;
    const int candidate = std::stoi(value, &parsed);
    if (parsed != value.size() || candidate < 0) {
      return false;
    }
    *index = candidate;
    return true;
  } catch (const std::exception&) {
    return false;
  }
}

}  // namespace

int main(int argc, char** argv) {
  if (argc < 2 || argc > 3) {
    std::cerr << "Usage: " << argv[0]
              << " MODEL_PATH [CAMERA_INDEX_OR_GSTREAMER_PIPELINE]\n";
    return EXIT_FAILURE;
  }

  std::ifstream model_file(argv[1], std::ios::binary);
  if (!model_file) {
    std::cerr << "Could not open model file: " << argv[1] << '\n';
    return EXIT_FAILURE;
  }
  model_file.close();

  cv::VideoCapture camera;
  const std::string camera_source = argc == 3 ? argv[2] : "0";
  int camera_index = 0;
  if (IsCameraIndex(camera_source, &camera_index)) {
    camera.open(camera_index, cv::CAP_V4L2);
  } else {
    camera.open(camera_source, cv::CAP_GSTREAMER);
  }
  if (!camera.isOpened()) {
    std::cerr << "Could not open camera source: " << camera_source << '\n';
    return EXIT_FAILURE;
  }
  camera.set(cv::CAP_PROP_FRAME_WIDTH, 640);
  camera.set(cv::CAP_PROP_FRAME_HEIGHT, 480);
  camera.set(cv::CAP_PROP_FPS, 30);

  MpFaceDetectorOptions options{};
  options.base_options.model_asset_path = argv[1];
  options.base_options.delegate = MP_DELEGATE_CPU;
  options.base_options.cpu_num_threads = 4;
  options.running_mode = MP_RUNNING_MODE_VIDEO;
  options.min_detection_confidence = 0.5f;
  options.min_suppression_threshold = 0.3f;

  MpFaceDetectorPtr detector = nullptr;
  char* error_message = nullptr;
  const MpStatus create_status =
      MpFaceDetectorCreate(&options, &detector, &error_message);
  if (!CheckStatus(create_status, error_message)) {
    return EXIT_FAILURE;
  }

  const auto start = std::chrono::steady_clock::now();
  int64_t previous_timestamp_ms = -1;
  bool success = true;
  std::signal(SIGINT, RequestStop);
  std::signal(SIGTERM, RequestStop);
  while (!stop_requested) {
    cv::Mat frame;
    if (!camera.read(frame)) {
      if (stop_requested) {
        break;
      }
      std::cerr << "Could not read a frame from the camera\n";
      success = false;
      break;
    }

    cv::Mat rgb_frame;
    cv::cvtColor(frame, rgb_frame, cv::COLOR_BGR2RGB);
    if (!rgb_frame.isContinuous()) {
      rgb_frame = rgb_frame.clone();
    }

    MpImagePtr image = nullptr;
    error_message = nullptr;
    MpStatus status = MpImageCreateFromUint8Data(
        kMpImageFormatSrgb, rgb_frame.cols, rgb_frame.rows, rgb_frame.data,
        static_cast<int>(rgb_frame.total() * rgb_frame.elemSize()), &image,
        &error_message);
    if (!CheckStatus(status, error_message)) {
      success = false;
      break;
    }

    const auto elapsed =
        std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now() - start)
            .count();
    const int64_t timestamp_ms =
        std::max<int64_t>(elapsed, previous_timestamp_ms + 1);
    previous_timestamp_ms = timestamp_ms;

    MpFaceDetectorResult result{};
    error_message = nullptr;
    status = MpFaceDetectorDetectForVideo(detector, image, nullptr, timestamp_ms,
                                          &result, &error_message);
    MpImageFree(image);
    if (!CheckStatus(status, error_message)) {
      success = false;
      break;
    }

    // Return to the line start and erase it, so no old boxes remain.
    std::cout << "\r\033[2KFaces detected: " << result.detections_count;
    for (uint32_t i = 0; i < result.detections_count; ++i) {
      const MpRect& box = result.detections[i].bounding_box;
      std::cout << " [" << box.left << ',' << box.top << " - " << box.right
                << ',' << box.bottom << ']';
    }
    std::cout << std::flush;
    MpFaceDetectorCloseResult(&result);
  }

  std::cout << '\n';
  camera.release();
  error_message = nullptr;
  const MpStatus close_status = MpFaceDetectorClose(detector, &error_message);
  return CheckStatus(close_status, error_message) && success ? EXIT_SUCCESS
                                                              : EXIT_FAILURE;
}
