#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include "mediapipe/framework/formats/image.h"
#include "mediapipe/framework/formats/image_frame.h"
#include "mediapipe/tasks/cc/vision/face_landmarker/face_landmarker.h"
#include "opencv2/highgui.hpp"
#include "opencv2/imgproc.hpp"
#include "opencv2/videoio.hpp"

namespace {

constexpr char kWindowName[] = "Clio Eye Tracking";
constexpr int kCalibrationFrames = 20;
constexpr double kEyeDistanceMeters = 0.063;
constexpr double kHorizontalFovRadians = 1.0471975512;

using GazeFeature = cv::Point2f;
using Landmark =
    mediapipe::tasks::components::containers::NormalizedLandmark;

struct CalibrationTarget {
  cv::Point2f screen;
  const char* label;
};

const std::array<CalibrationTarget, 5> kTargets{{
    {{0.08F, 0.08F}, "oben links"},
    {{0.92F, 0.08F}, "oben rechts"},
    {{0.92F, 0.92F}, "unten rechts"},
    {{0.08F, 0.92F}, "unten links"},
    {{0.50F, 0.50F}, "Mitte"},
}};

const cv::Rect kCalibrateButton(195, 16, 250, 48);

struct AppState {
  int target_index = -1;
  int frames_collected = 0;
  GazeFeature feature_sum{0.0F, 0.0F};
  std::vector<GazeFeature> gaze_samples;
  std::vector<cv::Point2f> screen_samples;
  cv::Mat gaze_to_screen;
  std::string message = "Kamera wird gestartet";

  bool calibrating() const { return target_index >= 0; }
  bool calibrated() const { return !gaze_to_screen.empty(); }
};

cv::Point2f ToPixel(const Landmark& landmark, const cv::Size& size) {
  return {landmark.x * static_cast<float>(size.width),
          landmark.y * static_cast<float>(size.height)};
}

bool ExtractGazeFeature(
    const mediapipe::tasks::vision::face_landmarker::FaceLandmarkerResult&
        result,
    const cv::Size& frame_size, GazeFeature* feature,
    std::array<cv::Point2f, 2>* eye_centers,
    std::array<cv::Point2f, 2>* iris_centers) {
  if (result.face_landmarks.empty() ||
      result.face_landmarks.front().landmarks.size() < 478) {
    return false;
  }

  const auto& landmarks = result.face_landmarks.front().landmarks;
  const std::array<std::array<int, 5>, 2> eye_indices{{
      {{33, 133, 159, 145, 468}},
      {{362, 263, 386, 374, 473}},
  }};
  float normalized_x = 0.0F;
  float normalized_y = 0.0F;

  for (std::size_t eye = 0; eye < eye_indices.size(); ++eye) {
    const auto& indices = eye_indices[eye];
    const auto& outer = landmarks[indices[0]];
    const auto& inner = landmarks[indices[1]];
    const auto& upper = landmarks[indices[2]];
    const auto& lower = landmarks[indices[3]];
    const auto& iris = landmarks[indices[4]];

    const float eye_width = std::hypot(inner.x - outer.x, inner.y - outer.y);
    const float eye_height = std::hypot(lower.x - upper.x, lower.y - upper.y);
    if (eye_width < 1e-5F || eye_height < 1e-5F) {
      return false;
    }

    const float dx = iris.x - outer.x;
    const float dy = iris.y - outer.y;
    const float width_squared = eye_width * eye_width;
    const float along_eye = (dx * (inner.x - outer.x) +
                             dy * (inner.y - outer.y)) /
                            width_squared;
    const float eye_mid_y = (upper.y + lower.y) * 0.5F;
    const float vertical = (iris.y - eye_mid_y) / eye_height + 0.5F;
    normalized_x += along_eye;
    normalized_y += vertical;
    (*eye_centers)[eye] =
        ToPixel(landmarks[indices[0]], frame_size) * 0.5F +
        ToPixel(landmarks[indices[1]], frame_size) * 0.5F;
    (*iris_centers)[eye] = ToPixel(iris, frame_size);
  }

  *feature = {normalized_x * 0.5F, normalized_y * 0.5F};
  return true;
}

bool FitCalibration(AppState* state) {
  if (state->gaze_samples.size() < 4 ||
      state->gaze_samples.size() != state->screen_samples.size()) {
    return false;
  }

  float min_x = state->gaze_samples.front().x;
  float max_x = min_x;
  float min_y = state->gaze_samples.front().y;
  float max_y = min_y;
  for (const auto& sample : state->gaze_samples) {
    min_x = std::min(min_x, sample.x);
    max_x = std::max(max_x, sample.x);
    min_y = std::min(min_y, sample.y);
    max_y = std::max(max_y, sample.y);
  }
  if (max_x - min_x < 0.04F || max_y - min_y < 0.04F) {
    return false;
  }

  cv::Mat gaze(static_cast<int>(state->gaze_samples.size()), 3, CV_32F);
  cv::Mat screen(static_cast<int>(state->screen_samples.size()), 2, CV_32F);
  for (int i = 0; i < gaze.rows; ++i) {
    gaze.at<float>(i, 0) = state->gaze_samples[i].x;
    gaze.at<float>(i, 1) = state->gaze_samples[i].y;
    gaze.at<float>(i, 2) = 1.0F;
    screen.at<float>(i, 0) = state->screen_samples[i].x;
    screen.at<float>(i, 1) = state->screen_samples[i].y;
  }

  return cv::solve(gaze, screen, state->gaze_to_screen, cv::DECOMP_SVD);
}

void StartCalibration(AppState* state) {
  state->target_index = 0;
  state->frames_collected = 0;
  state->feature_sum = {0.0F, 0.0F};
  state->gaze_samples.clear();
  state->screen_samples.clear();
  state->gaze_to_screen.release();
  state->message = "Blick auf den Marker richten, dann Leertaste druecken";
}

void OnMouse(int event, int x, int y, int, void* user_data) {
  if (event != cv::EVENT_LBUTTONUP ||
      !kCalibrateButton.contains(cv::Point(x, y))) {
    return;
  }
  StartCalibration(static_cast<AppState*>(user_data));
}

cv::Point ProjectPoint(double x, double y, double z, double focal_length,
                       double center_x, double center_y) {
  if (z <= 1e-4) {
    return {-1, -1};
  }
  return {static_cast<int>(std::lround(center_x + focal_length * x / z)),
          static_cast<int>(std::lround(center_y + focal_length * y / z))};
}

void DrawEyeRays(cv::Mat* frame, const GazeFeature& feature,
                 const std::array<cv::Point2f, 2>& eye_centers,
                 const std::array<cv::Point2f, 2>& iris_centers) {
  const double focal = frame->cols / (2.0 * std::tan(kHorizontalFovRadians / 2));
  const double center_x = frame->cols / 2.0;
  const double center_y = frame->rows / 2.0;
  const double eye_separation =
      std::max(1.0, cv::norm(eye_centers[0] - eye_centers[1]));
  const double eye_depth = focal * kEyeDistanceMeters / eye_separation;

  const double yaw = (static_cast<double>(feature.x) - 0.5) * 0.7;
  const double pitch = (0.5 - static_cast<double>(feature.y)) * 0.45;
  const cv::Vec3d direction(std::sin(yaw) * std::cos(pitch),
                            -std::sin(pitch),
                            std::cos(yaw) * std::cos(pitch));

  for (std::size_t i = 0; i < iris_centers.size(); ++i) {
    const double x = (iris_centers[i].x - center_x) * eye_depth / focal;
    const double y = (iris_centers[i].y - center_y) * eye_depth / focal;
    const cv::Point start = ProjectPoint(x, y, eye_depth, focal, center_x,
                                         center_y);
    const cv::Point end =
        ProjectPoint(x + direction[0] * 0.10, y + direction[1] * 0.10,
                     eye_depth + direction[2] * 0.10, focal, center_x,
                     center_y);
    if (start.x >= 0 && end.x >= 0) {
      cv::line(*frame, start, end, cv::Scalar(40, 220, 255), 2, cv::LINE_AA);
      cv::circle(*frame, start, 4, cv::Scalar(40, 220, 255), -1,
                 cv::LINE_AA);
    }
  }
}

void DrawOverlay(cv::Mat* frame, const AppState& state,
                 const std::string& gaze_status) {
  cv::rectangle(*frame, kCalibrateButton, cv::Scalar(45, 80, 40), cv::FILLED);
  cv::rectangle(*frame, kCalibrateButton, cv::Scalar(220, 220, 220), 1);
  cv::putText(*frame, "Augen kalibrieren (C)", {28, 47},
              cv::FONT_HERSHEY_SIMPLEX, 0.62, cv::Scalar(255, 255, 255), 1,
              cv::LINE_AA);
  cv::putText(*frame, gaze_status, {20, 92}, cv::FONT_HERSHEY_SIMPLEX, 0.7,
              cv::Scalar(255, 255, 255), 2, cv::LINE_AA);
  cv::putText(*frame, "Strahlen: ca. 10 cm", {20, 122},
              cv::FONT_HERSHEY_SIMPLEX, 0.55, cv::Scalar(40, 220, 255), 1,
              cv::LINE_AA);
  if (!state.calibrating()) {
    cv::putText(*frame, state.message, {20, 152}, cv::FONT_HERSHEY_SIMPLEX,
                0.5, cv::Scalar(220, 220, 220), 1, cv::LINE_AA);
  }

  if (state.calibrating()) {
    const auto& target =
        kTargets[static_cast<std::size_t>(state.target_index)];
    const cv::Point marker(
        static_cast<int>(target.screen.x * frame->cols),
        static_cast<int>(target.screen.y * frame->rows));
    cv::circle(*frame, marker, 19, cv::Scalar(50, 230, 70), 3, cv::LINE_AA);
    cv::circle(*frame, marker, 4, cv::Scalar(50, 230, 70), -1, cv::LINE_AA);
    const std::string prompt =
        "Kalibrierung " + std::to_string(state.target_index + 1) + "/5: " +
        target.label;
    cv::putText(*frame, prompt, {20, 152}, cv::FONT_HERSHEY_SIMPLEX, 0.5,
                cv::Scalar(255, 255, 255), 1, cv::LINE_AA);
    cv::putText(*frame, state.message, {20, 176}, cv::FONT_HERSHEY_SIMPLEX,
                0.5, cv::Scalar(255, 255, 255), 1, cv::LINE_AA);
  } else {
    cv::putText(*frame, "C: kalibrieren | R: zuruecksetzen | Q: beenden",
                {20, frame->rows - 22}, cv::FONT_HERSHEY_SIMPLEX, 0.52,
                cv::Scalar(255, 255, 255), 1, cv::LINE_AA);
  }
}

}  // namespace

int main(int argc, char** argv) {
  std::string model_path = "eye_tracking/models/face_landmarker.task";
  int camera_index = 0;
  for (int i = 1; i < argc; ++i) {
    const std::string argument(argv[i]);
    if (argument.rfind("--model=", 0) == 0) {
      model_path = argument.substr(8);
    } else if (argument.rfind("--camera=", 0) == 0) {
      try {
        camera_index = std::stoi(argument.substr(9));
      } catch (const std::exception&) {
        std::cerr << "Ungueltige Kamera-ID: " << argument << '\n';
        return 2;
      }
    } else {
      std::cerr << "Unbekanntes Argument: " << argument
                << "\nVerwendung: eye_tracking [--model=PFAD] [--camera=ID]\n";
      return 2;
    }
  }

  mediapipe::tasks::vision::face_landmarker::FaceLandmarkerOptions options;
  options.base_options.model_asset_path = model_path;
  options.running_mode = mediapipe::tasks::vision::core::RunningMode::VIDEO;
  options.output_facial_transformation_matrixes = false;
  auto landmarker =
      mediapipe::tasks::vision::face_landmarker::FaceLandmarker::Create(
          std::make_unique<
              mediapipe::tasks::vision::face_landmarker::FaceLandmarkerOptions>(
              std::move(options)));
  if (!landmarker.ok()) {
    std::cerr << "MediaPipe Face Landmarker konnte nicht gestartet werden: "
              << landmarker.status() << '\n';
    return 1;
  }

  cv::VideoCapture camera(camera_index);
  if (!camera.isOpened()) {
    std::cerr << "Kamera " << camera_index << " konnte nicht geoeffnet werden.\n";
    return 1;
  }
  camera.set(cv::CAP_PROP_FRAME_WIDTH, 640);
  camera.set(cv::CAP_PROP_FRAME_HEIGHT, 480);

  AppState state;
  state.message = "Mit C Augen kalibrieren";
  cv::namedWindow(kWindowName, cv::WINDOW_AUTOSIZE);
  cv::setMouseCallback(kWindowName, OnMouse, &state);

  cv::Mat frame;
  int64_t timestamp_ms = 0;
  int exit_code = 0;
  for (;;) {
    if (!camera.read(frame)) {
      std::cerr << "Kamerafeed wurde unterbrochen.\n";
      exit_code = 1;
      break;
    }

    cv::Mat rgb;
    cv::cvtColor(frame, rgb, cv::COLOR_BGR2RGB);
    auto image_frame = std::make_shared<mediapipe::ImageFrame>(
        mediapipe::ImageFormat::SRGB, rgb.cols, rgb.rows, 1);
    std::memcpy(image_frame->MutablePixelData(), rgb.data,
                rgb.total() * rgb.elemSize());
    mediapipe::Image image(image_frame);

    auto result = (*landmarker)->DetectForVideo(image, timestamp_ms++);
    if (!result.ok()) {
      std::cerr << "MediaPipe-Frame fehlgeschlagen: " << result.status()
                << '\n';
      exit_code = 1;
      break;
    }

    GazeFeature feature;
    std::array<cv::Point2f, 2> eye_centers{};
    std::array<cv::Point2f, 2> iris_centers{};
    const bool eyes_found = ExtractGazeFeature(
        *result, frame.size(), &feature, &eye_centers, &iris_centers);
    std::string gaze_status = "Kein Gesicht erkannt";

    if (eyes_found) {
      DrawEyeRays(&frame, feature, eye_centers, iris_centers);
      if (state.calibrating()) {
        if (state.frames_collected > 0) {
          state.feature_sum += feature;
          ++state.frames_collected;
          if (state.frames_collected >= kCalibrationFrames) {
            const auto& target =
                kTargets[static_cast<std::size_t>(state.target_index)];
            state.gaze_samples.push_back(
                state.feature_sum * (1.0F / kCalibrationFrames));
            state.screen_samples.push_back(target.screen);
            ++state.target_index;
            state.frames_collected = 0;
            state.feature_sum = {0.0F, 0.0F};
            if (state.target_index == static_cast<int>(kTargets.size())) {
              state.target_index = -1;
              if (FitCalibration(&state)) {
                state.message = "Kalibrierung abgeschlossen";
              } else {
                state.message =
                    "Zu wenig Blickbewegung - mit C erneut kalibrieren";
              }
            } else {
              state.message =
                  "Blick auf den Marker richten, dann Leertaste druecken";
            }
          }
        }
      }

      if (state.calibrated()) {
        const cv::Mat gaze_row =
            (cv::Mat_<float>(1, 3) << feature.x, feature.y, 1.0F);
        const cv::Mat predicted = gaze_row * state.gaze_to_screen;
        const float screen_x = predicted.at<float>(0, 0);
        const float screen_y = predicted.at<float>(0, 1);
        const bool on_screen = screen_x >= 0.0F && screen_x <= 1.0F &&
                               screen_y >= 0.0F && screen_y <= 1.0F;
        gaze_status =
            on_screen ? "Blick: auf dem Display" : "Blick: nicht auf dem Display";
      } else if (!state.calibrating()) {
        gaze_status = "Blick: nicht kalibriert";
      }
    } else if (state.calibrating() && state.frames_collected > 0) {
      state.message = "Kein Gesicht erkannt - bitte erneut versuchen";
      state.frames_collected = 0;
      state.feature_sum = {0.0F, 0.0F};
    }

    DrawOverlay(&frame, state, gaze_status);
    cv::imshow(kWindowName, frame);
    const int key = cv::waitKey(1) & 0xFF;
    if (key == 'q' || key == 27) {
      break;
    }
    if (key == 'c' || key == 'C') {
      StartCalibration(&state);
    } else if (key == 'r' || key == 'R') {
      state = AppState{};
      state.message = "Kalibrierung zurueckgesetzt";
    } else if (key == ' ' && state.calibrating() && eyes_found &&
               state.frames_collected == 0) {
      state.frames_collected = 1;
      state.feature_sum = feature;
      state.message = "Blick wird erfasst";
    }
  }

  camera.release();
  cv::destroyAllWindows();
  return exit_code;
}
