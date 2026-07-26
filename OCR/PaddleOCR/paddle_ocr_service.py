# =========================================================
# Reusable PaddleOCR Service
#
# File:
# OCR/PaddleOCR/paddle_ocr_service.py
#
# Compatible with newer PaddleOCR / PaddleX API.
#
# Responsibility:
# Receive an OpenCV frame and return:
#
# text
# confidence score
# OCR bounding box
# =========================================================

from paddleocr import PaddleOCR


# =========================================================
# PADDLE OCR SERVICE
# =========================================================

class PaddleOCRService:

    def __init__(
        self,
        language="en",
        confidence_threshold=0.60
    ):

        print(
            "\n[OCR] Loading PaddleOCR..."
        )


        # =================================================
        # OCR CONFIGURATION
        # =================================================

        self.confidence_threshold = (

            float(
                confidence_threshold
            )
        )


        # =================================================
        # CREATE ONE SHARED PADDLEOCR MODEL
        #
        # New PaddleOCR versions configure orientation
        # processing during model initialization.
        #
        # Therefore, do not use:
        #
        # use_angle_cls=True
        #
        # or:
        #
        # cls=True
        #
        # during prediction.
        # =================================================

        self.ocr = PaddleOCR(

            lang=
                language,

            use_doc_orientation_classify=
                False,

            use_doc_unwarping=
                False,

            use_textline_orientation=
                True
        )


        print(
            "[OCR] PaddleOCR ready"
        )


        print(

            "[OCR] Confidence threshold:",

            self.confidence_threshold
        )


    # =====================================================
    # READ TEXT FROM OPENCV FRAME
    # =====================================================

    def read(
        self,
        frame
    ):

        detected_texts = []


        try:

            # =============================================
            # VALIDATE CAMERA FRAME
            # =============================================

            if frame is None:

                print(
                    "[OCR] Empty frame received"
                )

                return detected_texts


            # =============================================
            # RUN NEW PADDLEOCR API
            #
            # IMPORTANT:
            #
            # Do not pass:
            #
            # cls=True
            #
            # The new predict() API does not support it.
            # =============================================

            results = (

                self.ocr.predict(

                    frame
                )
            )


            # =============================================
            # NO OCR RESULT
            # =============================================

            if not results:

                return detected_texts


            # =============================================
            # PROCESS EACH OCR RESULT
            # =============================================

            for page_result in results:


                # =========================================
                # GET RESULT JSON
                # =========================================

                result_data = (

                    page_result.json
                )


                # Some PaddleOCR versions expose json
                # as a method rather than a property.

                if callable(

                    result_data

                ):

                    result_data = (

                        result_data()
                    )


                # =========================================
                # VALIDATE RESULT DATA
                # =========================================

                if not isinstance(

                    result_data,

                    dict

                ):

                    continue


                # =========================================
                # NEW PADDLEOCR RESULT FORMAT
                #
                # Usually:
                #
                # {
                #     "res": {
                #         "rec_texts": [],
                #         "rec_scores": [],
                #         "rec_polys": []
                #     }
                # }
                # =========================================

                if (

                    "res"

                    in

                    result_data

                ):

                    result_data = (

                        result_data["res"]
                    )


                # =========================================
                # READ DETECTED TEXT
                # =========================================

                texts = (

                    result_data.get(

                        "rec_texts",

                        []
                    )
                )


                # =========================================
                # READ CONFIDENCE SCORES
                # =========================================

                scores = (

                    result_data.get(

                        "rec_scores",

                        []
                    )
                )


                # =========================================
                # READ OCR POLYGONS
                #
                # rec_polys normally contains four-point
                # OCR bounding boxes.
                # =========================================

                boxes = (

                    result_data.get(

                        "rec_polys",

                        []
                    )
                )


                # =========================================
                # FALLBACK TO RECTANGULAR OCR BOXES
                # =========================================

                if (

                    boxes is None

                    or

                    len(boxes) == 0

                ):

                    boxes = (

                        result_data.get(

                            "rec_boxes",

                            []
                        )
                    )


                # =========================================
                # PROCESS DETECTED TEXT
                # =========================================

                for index, text in enumerate(

                    texts

                ):


                    # =====================================
                    # CLEAN OCR TEXT
                    # =====================================

                    clean_text = (

                        str(text)

                        .strip()
                    )


                    if not clean_text:

                        continue


                    # =====================================
                    # GET CONFIDENCE
                    # =====================================

                    score = (

                        float(

                            scores[index]

                        )

                        if

                        index < len(scores)

                        else

                        0.0
                    )


                    # =====================================
                    # IGNORE LOW-CONFIDENCE OCR
                    # =====================================

                    if (

                        score

                        <

                        self.confidence_threshold

                    ):

                        continue


                    # =====================================
                    # GET OCR BOUNDING BOX
                    # =====================================

                    box = None


                    if (

                        index

                        <

                        len(boxes)

                    ):

                        box = (

                            boxes[index]
                        )


                        # Convert NumPy arrays into
                        # normal Python lists.

                        if hasattr(

                            box,

                            "tolist"

                        ):

                            box = (

                                box.tolist()
                            )


                    # =====================================
                    # ADD OCR RESULT
                    # =====================================

                    detected_texts.append({

                        "text":
                            clean_text,

                        "score":
                            score,

                        "box":
                            box
                    })


        except Exception as error:

            print(

                "[OCR ERROR]",

                str(error)
            )


        return detected_texts