import React, { useRef } from 'react';
import { Ellipse, Group, Image as KonvaImage, Line, Rect, Text } from 'react-konva';
import { localBox, resizeItem } from '../domain/geometry';
import { fontFamily } from '../domain/fonts';
import { applyVars, applyVarsToHtml } from '../domain/variables';
import { fitText } from '../rendering/textFit';
import { useCodeGenerator } from '../utils/rendering';
import { useStore } from '../store';
import { useCanvasImage, useHtmlRasterizer } from '../rendering/useCanvasResources';


const RasterizedHtml = ({ html, width, height, font }) => {
  const image = useHtmlRasterizer(html, width, height, font);

  if (!image) {
    return null;
  }

  return <KonvaImage image={image} width={width} height={height} />;
};

const URLImage = ({ src, width, height }) => {
  const image = useCanvasImage(src);

  if (!image) {
    return <Rect width={width} height={height} fill="transparent" />;
  }

  return <KonvaImage image={image} width={width} height={height} />;
};

const CodeImage = ({ type, data, barcodeType, width, height }) => {
  const src = useCodeGenerator(type, data, barcodeType);

  if (!src) {
    return <Rect width={width} height={height} fill="#e5e7eb" />;
  }

  return <URLImage src={src} width={width} height={height} />;
};

const renderItemBorder = (item, visualW, approxHeight) => {
  const thickness = item.border_thickness || 4;

  if (item.border_style === 'box') {
    return <Rect width={visualW} height={approxHeight} stroke="black" strokeWidth={thickness} listening={false} />;
  }

  if (item.border_style === 'top') {
    return <Line points={[0, 0, visualW, 0]} stroke="black" strokeWidth={thickness} listening={false} />;
  }

  if (item.border_style === 'bottom') {
    return <Line points={[0, approxHeight, visualW, approxHeight]} stroke="black" strokeWidth={thickness} listening={false} />;
  }

  if (item.border_style === 'cut_line') {
    return <Line points={[0, approxHeight + 2, visualW, approxHeight + 2]} stroke="black" strokeWidth={thickness} dash={[10, 10]} listening={false} />;
  }

  return null;
};

function CanvasItemNode({
  item,
  record,
  canvasWidth,
  canvasHeight,
  interactive = false,
  zoomScale = 1,
  onPointerDown,
  onPointerClick,
  onDragStart,
  onDragMove,
  onDragEnd
}) {
  const substitutedText = applyVars(item.text, record);
  const substitutedHtml = applyVarsToHtml(item.html, record);
  const substitutedData = applyVars(item.data, record);

  const { width: visualW, height: approxHeight } = localBox(item, substitutedText);
  const activePad = Number(item.padding) || 0;
  const actualLineHeight = item.lineHeight ?? (String(substitutedText || '').includes('\n') ? 1.15 : 1);
  const groupRef = useRef(null);
  const defaultFont = useStore((state) => state.settings?.default_font);
  // Konva keeps what it measured, so text is made anew when a font arrives.
  const fontsVersion = useStore((state) => state.fontsVersion);
  const family = fontFamily(item.font, defaultFont);

  let activeItem = item;
  if (item.type === 'text' && item.fit_to_width && item.batch_scale_mode === 'individual') {
    activeItem = { ...item, size: fitText(item, substitutedText, defaultFont) };
  }

  const commonProps = interactive
    ? {
        ref: groupRef,
        id: `node-${item.id}`,
        x: Number(item.x) || 0,
        y: Number(item.y) || 0,
        rotation: activeItem.rotation || 0,
        draggable: activeItem.type !== 'cut_line_indicator',
        onPointerDown: (event) => onPointerDown?.(event, item),
        onPointerClick: (event) => onPointerClick?.(event, item),
        onDragStart: (event) => onDragStart?.(event, item),
        onDragMove: (event) => onDragMove?.(event, item),
        onDragEnd: (event) => onDragEnd?.(event, item),
        onTransformEnd: () => {
          const node = groupRef.current;
          if (!node) return;

          const scaleX = node.scaleX();
          const scaleY = node.scaleY();

          node.scale({ x: 1, y: 1 });
          useStore.getState().updateItem(item.id, {
            // Resize what is drawn: a value from the batch can need more lines than its placeholder.
            ...resizeItem({ ...item, width: visualW, height: approxHeight }, scaleX, scaleY), x: node.x(), y: node.y(), rotation: node.rotation()
          });
        }
      }
    : {
        x: Number(item.x) || 0,
        y: Number(item.y) || 0,
        rotation: activeItem.rotation || 0,
        listening: false
      };

  if (item.type === 'group') {
    return (
      <Group {...commonProps}>
        {interactive && <Rect width={visualW} height={approxHeight} fill="transparent" />}
        {(item.children || []).map((child) => (
          <CanvasItemNode
            key={child.id}
            item={child}
            record={record}
            canvasWidth={canvasWidth}
            canvasHeight={canvasHeight}
          />
        ))}
        {renderItemBorder(item, visualW, approxHeight)}
      </Group>
    );
  }

  let element = null;

  if (item.type === 'text') {
    const fontStyleAttr = [
      activeItem.italic ? 'italic' : '',
      activeItem.weight || 700
    ].filter(Boolean).join(' ') || 'normal';
    const actualColor = activeItem.color || (activeItem.invert ? 'white' : 'black');
    const actualBg = activeItem.bgColor || (activeItem.invert ? 'black' : (activeItem.bg_white ? 'white' : 'transparent'));
    const availWidth = Math.max(0, visualW - (activePad * 2));
    const availHeight = Math.max(0, approxHeight - (activePad * 2));

    element = (
      <Group>
        {actualBg !== 'transparent' && <Rect width={visualW} height={approxHeight} fill={actualBg} cornerRadius={2} listening={false} />}
        <Text
          key={fontsVersion}
          text={substitutedText}
          x={activePad}
          y={activePad}
          width={availWidth}
          height={availHeight}
          align={activeItem.align || 'center'}
          verticalAlign={activeItem.verticalAlign || 'middle'}
          fontFamily={family}
          fontStyle={fontStyleAttr}
          textDecoration={activeItem.underline ? 'underline' : ''}
          wrap={activeItem.no_wrap ? 'none' : 'word'}
          fontSize={activeItem.size}
          fill={actualColor}
          lineHeight={actualLineHeight}
        />
      </Group>
    );
  } else if (item.type === 'icon_text') {
    const capHeight = activeItem.size * 0.71;
    const konvaY = activeItem.text_y + capHeight - (activeItem.size * 0.76);

    element = (
      <Group>
        <Group x={activeItem.icon_x} y={activeItem.icon_y}>
          <URLImage src={activeItem.icon_src} width={activeItem.icon_size} height={activeItem.icon_size} />
        </Group>
        <Text
          key={fontsVersion}
          text={substitutedText}
          x={activeItem.text_x}
          y={konvaY}
          width={activeItem.width ? Math.max(0, visualW - activeItem.text_x) : undefined}
          align={activeItem.align || 'left'}
          fontSize={activeItem.size}
          fontFamily={family}
          fontStyle={(activeItem.weight || 700).toString()}
          fill="black"
          padding={0}
        />
      </Group>
    );
  } else if (item.type === 'shape') {
    if (item.shapeType === 'rect') {
      element = (
        <Rect
          width={visualW}
          height={approxHeight}
          fill={item.fill === 'transparent' ? undefined : item.fill}
          stroke={item.stroke !== 'transparent' ? item.stroke : undefined}
          strokeWidth={item.strokeWidth}
        />
      );
    } else if (item.shapeType === 'circle' || item.shapeType === 'ellipse') {
      element = (
        <Ellipse
          x={visualW / 2}
          y={approxHeight / 2}
          radiusX={visualW / 2}
          radiusY={approxHeight / 2}
          fill={item.fill === 'transparent' ? undefined : item.fill}
          stroke={item.stroke !== 'transparent' ? item.stroke : undefined}
          strokeWidth={item.strokeWidth}
        />
      );
    } else if (item.shapeType === 'line') {
      element = (
        <Line
          points={[0, 0, visualW, 0]}
          stroke={item.fill}
          strokeWidth={approxHeight}
          hitStrokeWidth={Math.max(approxHeight, 12 / zoomScale)}
        />
      );
    }
  } else if (item.type === 'barcode' || item.type === 'qrcode') {
    // A QR code only scans as a square.
    const side = Math.min(visualW, approxHeight);
    const [width, height] = item.type === 'qrcode' ? [side, side] : [visualW, approxHeight];
    element = (
      <Group x={(visualW - width) / 2} y={(approxHeight - height) / 2}>
        <CodeImage
          type={item.type}
          data={substitutedData === 0 ? '0' : (substitutedData || substitutedText || '')}
          barcodeType={item.barcode_type}
          width={width}
          height={height}
        />
      </Group>
    );
  } else if (item.type === 'image') {
    element = <URLImage src={item.src} width={visualW} height={approxHeight} />;
  } else if (item.type === 'html') {
    element = (
      <RasterizedHtml
        key={fontsVersion}
        html={substitutedHtml || ''}
        width={visualW}
        height={approxHeight}
        font={item.font || defaultFont}
      />
    );
  } else if (item.type === 'cut_line_indicator') {
    element = (
      <Line
        points={item.isVertical ? [0, 0, 0, canvasHeight] : [0, 0, canvasWidth, 0]}
        stroke="gray"
        strokeWidth={1}
        dash={[10, 10]}
        listening={false}
      />
    );
  }

  return (
    <Group {...commonProps}>
      {element}
      {renderItemBorder(item, visualW, approxHeight)}
    </Group>
  );
}

export default React.memo(CanvasItemNode);
